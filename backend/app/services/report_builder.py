"""
Phase 17 D: the report builder.

A report is a DEFINITION checked against the code catalogue below; nothing the client sends becomes SQL
except bound values. A definition:

    {"dataset": "attendance",
     "fields": ["employee_name", "date", "worked_hours"],             # the columns (without a group-by)
     "filters": [{"field": "date", "op": "relative", "value": "last_month"},
                 {"field": "department", "op": "in", "value": ["Assembly"]}],
     "match": "all",                                                   # all / any of the filters
     "group_by": [{"field": "department"}, {"field": "date", "bucket": "month"}],    # up to 2
     "aggregates": [{"fn": "count"}, {"fn": "sum", "field": "overtime_hours"}],
     "sort": [{"field": "count", "dir": "desc"}],                      # a column key (an aggregate's too)
     "limit": 1000}

Datasets: employees, attendance (a row per day), leave requests, payroll records, expense claims, assets,
review forms, helpdesk tickets. Every dataset reaches the employee (the row's person; an asset's holder),
so the person's name / code / department / designation / site / entity / manager / agency are columns of
every one, and HR scope applies: the base query is always on an employee-linked table joined to employees,
filtered by the viewer's entities (org_scope) on top of the session-wide rule.

Who:
    HR (role admin)       builds, previews and exports any definition; saves / shares / schedules unless an
                          auditor (auditors run and export, logged). An HR sub-role kept out of an area
                          (pay / performance / helpdesk) can't use its dataset.
    anyone a saved report is shared with (a manager)
                          runs it, never edits it: the rows are only their team (direct reports) and the
                          payroll / helpdesk datasets are refused.
Field-level security (17 C): a sensitive field the viewer may not see is masked in every row; grouping,
filtering, sorting or aggregating by it is refused (the answer would give it away).

Every run that leaves the screen is logged (report_builder_runs): an export, a saved report opened, a
scheduled send. Scheduled sends (run_due, from the scheduler) run as the report's owner and e-mail the file
through the same SMTP sender as the timesheet reports; without SMTP or recipients the run is "not_emailed"
and the file stays downloadable.
"""
from __future__ import annotations

import csv
import io
import re
import sys
from dataclasses import dataclass, field as dc_field
from datetime import date, datetime, time, timedelta
from typing import Any, Callable

from fastapi import HTTPException
from sqlalchemy import (Boolean, Date, Float, String, and_, case, cast, func, literal, literal_column, or_, select,
                        type_coerce)
from sqlalchemy.orm import Session, aliased

from app.models.agency import Agency
from app.models.asset import CONDITIONS as ASSET_CONDITIONS, STATUSES as ASSET_STATUSES, Asset, AssetCategory
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.models.expense import CLAIM_STATUSES, ExpenseClaim
from app.models.helpdesk import ACTIVE as TICKET_ACTIVE, PRIORITIES, STATUSES as TICKET_STATUSES, HelpCategory, HelpTicket
from app.models.leave import LEAVE_STATUSES, LeaveRequest
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.payroll import PayrollRecord
from app.models.performance import CYCLE_STATUSES, FORM_STATUSES, ReviewCycle, ReviewForm
from app.models.report_builder import ReportBuilderRun, SavedReport
from app.services import excel, location_service, report_engine

PREVIEW_ROWS = 50
ROW_CAP = 50_000
MAX_FIELDS = 40
MAX_FILTERS = 20
MAX_GROUPS = 2
MAX_AGGREGATES = 10
MAX_SORT = 3
MAX_RECIPIENTS = 20
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
FREQUENCIES = ("none", "daily", "weekly", "monthly")

TYPES = ("number", "date", "text", "bool", "time")
OPS = {
    "text":   ("contains", "not_contains", "eq", "ne", "in", "not_in", "is_empty", "not_empty"),
    "number": ("eq", "ne", "gt", "gte", "lt", "lte", "between", "is_empty", "not_empty"),
    "date":   ("relative", "between", "on", "before", "after", "is_empty", "not_empty"),
    "bool":   ("is",),
    "time":   ("is_empty", "not_empty"),
}
OP_LABELS = {
    "contains": "contains", "not_contains": "doesn't contain", "eq": "is", "ne": "is not", "in": "is one of",
    "not_in": "is none of", "is_empty": "is blank", "not_empty": "is not blank", "gt": "more than",
    "gte": "at least", "lt": "less than", "lte": "at most", "between": "between", "relative": "in",
    "on": "on", "before": "before", "after": "after", "is": "is",
}
RELATIVE = {
    "today": "Today", "yesterday": "Yesterday", "this_week": "This week", "last_week": "Last week",
    "this_month": "This month", "last_month": "Last month", "this_quarter": "This quarter",
    "last_quarter": "Last quarter", "this_year": "This year", "last_year": "Last year",
    "last_7_days": "The last 7 days", "last_30_days": "The last 30 days", "last_90_days": "The last 90 days",
    "next_30_days": "The next 30 days",
}
AGGREGATES = {"count": "Count", "count_distinct": "Count of different", "sum": "Total", "avg": "Average",
              "min": "Lowest", "max": "Highest"}
BUCKETS = ("day", "month", "year")
NO_VALUE_OPS = ("is_empty", "not_empty")


# ─────────────────────────────────────────────────────────────── errors

def _errs(items: list[tuple[list, str]]) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"} for loc, msg in items])


def _err(loc: list, msg: str) -> HTTPException:
    return _errs([(loc, msg)])


# ─────────────────────────────────────────────────────────────── the catalogue

@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: str                                   # TYPES
    expr: Callable[["Ctx"], Any]
    group: str = "Person"                       # the checkbox group in the editor
    sensitive: str | None = None                # the field-security key (services/field_security.py)
    options: tuple | None = None                # fixed values for "is one of"
    dynamic: str | None = None                  # department / site / entity: values from the database
    groupable: bool | None = None               # default: text, date and bool fields
    filterable: bool = True
    decimals: int = 2

    @property
    def can_group(self) -> bool:
        return self.groupable if self.groupable is not None else self.type in ("text", "date", "bool")


@dataclass
class Dataset:
    key: str
    label: str
    description: str
    model: Any
    link: Callable[["Ctx"], Any] | None        # the row's employee id (None: the employees table itself)
    fields: list[Field]
    default_fields: list[str]
    default_sort: list[dict]
    outer: bool = False                         # rows without a person (an asset in stock)
    joins: Callable[["Ctx", Any], Any] | None = None
    where: Callable[["Ctx"], Any] | None = None  # always applied
    unowned: Callable[["Ctx", Any], Any] | None = None   # outer datasets: rows without a person HR may see (locs)
    area: str | None = None                     # the HR area (17 C) needed: pay / performance / helpdesk
    hr_only: bool = False                       # never for a manager's team run
    note: str | None = None
    by_key: dict = dc_field(default_factory=dict)


class Ctx:
    """What a query is built with: the joined aliases, the database dialect and today's date."""

    def __init__(self, db: Session, today: date):
        self.db, self.today = db, today
        self.viewer = None                      # §78 C: who runs it (restricted cases stay out)
        self.dialect = db.get_bind().dialect.name
        self.L = aliased(Location, name="rb_site")
        self.Ent = aliased(LegalEntity, name="rb_entity")
        self.M = aliased(Employee, name="rb_manager")
        self.Ag = aliased(Agency, name="rb_agency")
        self.AL = aliased(Location, name="rb_asset_site")
        self.Asg = aliased(Employee, name="rb_assignee")
        loc = (db.query(Location).execution_options(skip_scope=True)
               .filter(Location.is_default == True).first())  # noqa: E712
        ent = (db.query(LegalEntity).execution_options(skip_scope=True)
               .filter(LegalEntity.is_default == True).first())  # noqa: E712
        self.default_loc_id = loc.id if loc is not None else None
        self.default_ent_id = (loc.entity_id if loc is not None and loc.entity_id else ent.id if ent is not None else None)

    # dialect helpers (SQLite in the tests, PostgreSQL in production)
    def day(self, col):
        return func.date(col, type_=Date) if self.dialect == "sqlite" else cast(col, Date)

    def hours_between(self, a, b):
        if self.dialect == "sqlite":
            return (func.julianday(b) - func.julianday(a)) * 24.0
        return func.extract("epoch", b - a) / 3600.0

    def bucket(self, col, bucket: str):
        if self.dialect == "sqlite":
            return func.strftime("%Y-%m" if bucket == "month" else "%Y", col, type_=String)
        return func.to_char(col, "YYYY-MM" if bucket == "month" else "YYYY", type_=String)

    def month_start(self, year, month):
        if self.dialect == "sqlite":
            return func.date(func.printf("%04d-%02d-01", year, month), type_=Date)
        return func.make_date(year, month, 1)


def _b(expr):
    return type_coerce(expr, Boolean)


def _f(expr):
    return type_coerce(expr, Float)


def _person_fields(owner: str = "Person") -> list[Field]:
    """The person columns every dataset has (an asset's are its holder's)."""
    g = owner
    return [
        Field("employee_name", "Name", "text", lambda c: Employee.name, g),
        Field("employee_code", "Employee code", "text", lambda c: Employee.employee_code, g),
        Field("employee_id", "Employee ID", "number", lambda c: Employee.id, g, groupable=False, decimals=0),
        Field("department", "Department", "text", lambda c: Employee.department, g, dynamic="department"),
        Field("designation", "Designation", "text", lambda c: Employee.designation, g),
        Field("site", "Site", "text", lambda c: c.L.name, g, dynamic="site"),
        Field("entity", "Entity", "text", lambda c: c.Ent.name, g, dynamic="entity"),
        Field("manager", "Manager", "text", lambda c: c.M.name, g),
        Field("agency", "Agency", "text", lambda c: c.Ag.name, g),
        Field("employment_type", "Employment type", "text", lambda c: Employee.employment_type, g,
              options=("full_time", "part_time", "contract", "intern")),
        Field("employee_active", "Still employed", "bool", lambda c: Employee.is_active, g),
    ]


def _employees() -> Dataset:
    E = Employee
    fields = _person_fields() + [
        Field("email", "E-mail", "text", lambda c: E.email, "Job", groupable=False),
        Field("employment_status", "Employment status", "text", lambda c: E.employment_status, "Job",
              options=("probation", "confirmed", "notice", "exited")),
        Field("join_date", "Joined on", "date", lambda c: c.day(E.join_date), "Job"),
        Field("last_working_day", "Last working day", "date", lambda c: E.last_working_day, "Job"),
        Field("probation_end", "Probation ends", "date", lambda c: E.probation_end, "Job"),
        Field("confirmed_on", "Confirmed on", "date", lambda c: E.confirmed_on, "Job"),
        Field("tenure_years", "Years of service", "number", lambda c: c.hours_between(
            E.join_date, literal(datetime.combine(c.today, time()))) / (24.0 * 365.25), "Job", decimals=1),
        Field("skill_grade", "Skill grade", "text", lambda c: E.skill_grade, "Job",
              options=("unskilled", "semi_skilled", "skilled", "highly_skilled")),
        Field("nationality", "Nationality", "text", lambda c: E.nationality, "Job"),
        Field("outdoor", "Works outdoors", "bool", lambda c: E.outdoor, "Job"),
        Field("pay_basis", "Paid", "text", lambda c: E.pay_basis, "Pay", options=("monthly", "daily", "hourly")),
        Field("monthly_salary", "Monthly salary", "number", lambda c: E.monthly_salary, "Pay",
              sensitive="monthly_salary"),
        Field("pay_rate", "Pay rate (day / hour)", "number", lambda c: E.pay_rate, "Pay", sensitive="pay_rate"),
        Field("date_of_birth", "Date of birth", "date", lambda c: E.date_of_birth, "Personal",
              sensitive="date_of_birth"),
        Field("phone", "Phone", "text", lambda c: E.phone, "Personal", sensitive="phone", groupable=False),
    ]
    return Dataset("employees", "Employees", "One row per person.", Employee, None, fields,
                   ["employee_name", "employee_code", "department", "designation", "site", "join_date"],
                   [{"field": "employee_name", "dir": "asc"}])


def _attendance() -> Dataset:
    A = AttendanceLog
    status = case((A.is_holiday == True, "holiday"), (A.is_weekend == True, "weekend"),  # noqa: E712
                  (A.login_time.is_(None), "absent"), (A.is_half_day == True, "half_day"),  # noqa: E712
                  (A.is_late == True, "late"), else_="present")  # noqa: E712
    def worked_expr(c):     # payroll_service.worked_minutes_of, in SQL
        both = and_(A.login_time.isnot(None), A.logout_time.isnot(None))
        span = c.hours_between(A.login_time, A.logout_time) * 60.0
        return case((func.coalesce(A.active_minutes, 0) > 0, A.active_minutes),
                    (A.worked_minutes.isnot(None), A.worked_minutes), (both, span), else_=0)

    g = "Day"
    fields = _person_fields() + [
        Field("date", "Date", "date", lambda c: A.date, g),
        Field("status", "Status", "text", lambda c: status, g,
              options=("present", "late", "half_day", "absent", "weekend", "holiday")),
        Field("check_in", "Check-in", "time", lambda c: A.login_time, g),
        Field("check_out", "Check-out", "time", lambda c: A.logout_time, g),
        Field("worked_minutes", "Minutes worked", "number", lambda c: _f(worked_expr(c)), g, decimals=0),
        Field("worked_hours", "Hours worked", "number", lambda c: _f(worked_expr(c)) / 60.0, g),
        Field("late", "Late", "bool", lambda c: A.is_late, g),
        Field("half_day", "Half day", "bool", lambda c: A.is_half_day, g),
        Field("overtime_minutes", "Overtime minutes", "number", lambda c: func.coalesce(A.overtime_minutes, 0), g,
              decimals=0),
        Field("overtime_hours", "Overtime hours", "number",
              lambda c: func.coalesce(A.overtime_minutes, 0) / 60.0, g),
        Field("weekend", "Weekly off", "bool", lambda c: A.is_weekend, g),
        Field("holiday", "Holiday", "bool", lambda c: A.is_holiday, g),
        Field("present", "Checked in", "bool", lambda c: _b(A.login_time.isnot(None)), g),
        Field("flagged", "Flagged punch", "bool", lambda c: _b(
            select(AttendancePunch.id).where(AttendancePunch.log_id == A.id,
                                             AttendancePunch.flagged == True).exists()), g),  # noqa: E712
    ]
    return Dataset("attendance", "Attendance (daily)", "One row per person per day with a punch or a mark. "
                   "Leave days without a punch are not rows: use the Leave dataset for those.",
                   AttendanceLog, lambda c: A.employee_id, fields,
                   ["employee_name", "date", "status", "check_in", "check_out", "worked_hours", "overtime_hours"],
                   [{"field": "date", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}])


def _leave() -> Dataset:
    R = LeaveRequest
    g = "Leave"
    fields = _person_fields() + [
        Field("leave_type", "Leave type", "text", lambda c: R.leave_type, g, dynamic="leave_type"),   # 38 A
        Field("status", "Status", "text", lambda c: R.status, g, options=LEAVE_STATUSES),
        Field("start_date", "From", "date", lambda c: R.start_date, g),
        Field("end_date", "To", "date", lambda c: R.end_date, g),
        Field("days", "Days", "number", lambda c: R.days_requested, g, decimals=1),
        Field("half_day", "Half day", "text", lambda c: R.half_day, g, options=("first", "second")),
        Field("hours", "Hours (short leave)", "number", lambda c: R.hours, g),
        Field("unpaid", "Unpaid (LOP)", "bool", lambda c: R.is_lop, g),
        Field("lop_days", "Unpaid days", "number", lambda c: func.coalesce(R.lop_days, 0), g, decimals=1),
        Field("reason", "Reason", "text", lambda c: R.reason, g, groupable=False),
        Field("applied_on", "Applied on", "date", lambda c: c.day(R.created_at), g),
    ]
    return Dataset("leave", "Leave requests", "One row per leave request.", LeaveRequest, lambda c: R.employee_id,
                   fields, ["employee_name", "leave_type", "start_date", "end_date", "days", "status"],
                   [{"field": "start_date", "dir": "desc"}])


def _payroll() -> Dataset:
    P = PayrollRecord
    g, money = "Payroll", "monthly_salary"     # every amount is pay: field security's pay rule

    def amount(key, label, col):
        return Field(key, label, "number", lambda c: func.coalesce(col, 0.0), "Amounts", sensitive=money)

    fields = _person_fields() + [
        Field("pay_month", "Month", "date", lambda c: c.month_start(P.year, P.month), g),
        Field("year", "Year", "number", lambda c: P.year, g, groupable=True, decimals=0),
        Field("month", "Month number", "number", lambda c: P.month, g, groupable=True, decimals=0),
        Field("status", "Status", "text", lambda c: P.status, g, options=("draft", "final")),
        Field("currency", "Currency", "text", lambda c: func.coalesce(P.currency, "INR"), g),
        Field("contractor", "Contractor statement", "bool", lambda c: _b(func.coalesce(P.is_contractor, False)), g),
        Field("paid_days", "Paid days", "number", lambda c: P.paid_days, g, decimals=1),
        Field("lop_days", "Unpaid days", "number", lambda c: func.coalesce(P.lop_days, 0), g, decimals=1),
        Field("late_days", "Late days", "number", lambda c: func.coalesce(P.late_days, 0), g, decimals=0),
        Field("overtime_hours", "Overtime hours (paid)", "number", lambda c: func.coalesce(P.overtime_hours, 0.0), g),
        Field("below_min_wage", "Below the minimum wage", "bool",
              lambda c: _b(func.coalesce(P.below_min_wage, False)), g),
        amount("basic", "Basic", P.basic_salary),
        amount("hra", "HRA", P.hra),
        amount("allowances", "Allowances", P.allowances_total),
        amount("overtime_pay", "Overtime pay", P.overtime_pay),
        amount("bonus", "Bonus", P.bonus),
        amount("gross", "Gross pay", P.gross_salary),
        amount("employee_pf", "Employee PF", P.employee_pf),
        amount("employer_pf", "Employer PF", P.employer_pf),
        amount("esi", "ESI", P.esi),
        amount("tds", "TDS", P.tds),
        amount("professional_tax", "Professional tax", P.professional_tax),
        amount("deductions", "Other deductions", P.deductions),
        amount("reimbursement", "Reimbursements", P.reimbursement),
        amount("arrears", "Arrears", P.arrears),
        amount("net", "Net pay", P.net_salary),
    ]
    return Dataset("payroll", "Payroll", "One row per person per month (drafts and final). Amounts are in each "
                   "entity's currency: group by currency before adding them up.", PayrollRecord,
                   lambda c: P.employee_id, fields,
                   ["employee_name", "pay_month", "status", "currency", "gross", "net"],
                   [{"field": "pay_month", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   area="pay", hr_only=True)


def _expenses() -> Dataset:
    X = ExpenseClaim
    g = "Claim"
    fields = _person_fields() + [
        Field("title", "Claim", "text", lambda c: X.title, g, groupable=False),
        Field("status", "Status", "text", lambda c: X.status, g, options=CLAIM_STATUSES),
        Field("currency", "Currency", "text", lambda c: X.currency, g),
        Field("total", "Claimed", "number", lambda c: func.coalesce(X.total, 0.0), g),
        Field("approved_total", "Approved", "number", lambda c: X.approved_total, g),
        Field("advance_offset", "Set against the advance", "number", lambda c: func.coalesce(X.advance_offset, 0.0), g),
        Field("payable", "Payable", "number", lambda c: X.payable, g),
        Field("for_trip", "For a trip", "bool", lambda c: _b(X.trip_id.isnot(None)), g),
        Field("submitted_on", "Submitted on", "date", lambda c: c.day(X.submitted_at), g),
        Field("paid_on", "Paid on", "date", lambda c: c.day(X.paid_at), g),
        Field("created_on", "Started on", "date", lambda c: c.day(X.created_at), g),
    ]
    return Dataset("expenses", "Expense claims", "One row per claim.", ExpenseClaim, lambda c: X.employee_id,
                   fields, ["employee_name", "title", "status", "currency", "total", "submitted_on"],
                   [{"field": "created_on", "dir": "desc"}])


def _assets() -> Dataset:
    A = Asset
    g = "Asset"
    fields = _person_fields("Holder") + [
        Field("tag", "Tag", "text", lambda c: A.tag, g, groupable=False),
        Field("asset_name", "Asset", "text", lambda c: A.name, g),
        Field("category", "Category", "text", lambda c: AssetCategory.name, g),
        Field("status", "Status", "text", lambda c: A.status, g, options=ASSET_STATUSES),
        Field("condition", "Condition", "text", lambda c: A.condition, g, options=ASSET_CONDITIONS),
        Field("serial", "Serial", "text", lambda c: A.serial, g, groupable=False),
        Field("asset_site", "Asset's site", "text", lambda c: c.AL.name, g, dynamic="site"),
        Field("purchase_date", "Bought on", "date", lambda c: A.purchase_date, g),
        Field("cost", "Cost", "number", lambda c: A.cost, g),
        Field("currency", "Currency", "text", lambda c: A.currency, g),
        Field("warranty_end", "Warranty ends", "date", lambda c: A.warranty_end, g),
        Field("amc_end", "AMC ends", "date", lambda c: A.amc_end, g),
        Field("assigned", "Assigned", "bool", lambda c: _b(A.holder_id.isnot(None)), g),
        Field("assigned_on", "Assigned on", "date", lambda c: c.day(A.assigned_at), g),
        Field("acknowledged", "Acknowledged", "bool", lambda c: _b(A.acknowledged_at.isnot(None)), g),
        Field("expected_return", "Due back", "date", lambda c: A.expected_return, g),
    ]

    def joins(c, stmt):
        return (stmt.join(AssetCategory, AssetCategory.id == A.category_id)
                .outerjoin(c.AL, c.AL.id == A.location_id))

    return Dataset("assets", "Assets", "One row per asset; the person columns are its holder's (blank when in "
                   "stock).", Asset, lambda c: A.holder_id, fields,
                   ["tag", "asset_name", "category", "status", "employee_name", "asset_site"],
                   [{"field": "tag", "dir": "asc"}], outer=True, joins=joins,
                   unowned=lambda c, locs: and_(A.holder_id.is_(None), A.location_id.in_(locs)))


def _reviews() -> Dataset:
    F = ReviewForm
    g = "Review"
    fields = _person_fields() + [
        Field("cycle", "Cycle", "text", lambda c: ReviewCycle.name, g),
        Field("cycle_status", "Cycle status", "text", lambda c: ReviewCycle.status, g, options=CYCLE_STATUSES),
        Field("period_end", "Period ends", "date", lambda c: ReviewCycle.period_end, g),
        Field("status", "Form status", "text", lambda c: F.status, g, options=FORM_STATUSES),
        Field("worker", "Shop floor form", "bool", lambda c: F.worker, g),
        Field("goals_score", "Goals score", "number", lambda c: F.goals_score, g),
        Field("competency_score", "Competency score", "number", lambda c: F.competency_score, g),
        Field("overall_score", "Overall score", "number", lambda c: F.overall_score, g),
        Field("proposed_rating", "Proposed rating", "number", lambda c: F.proposed_rating, g, groupable=True,
              decimals=0),
        Field("final_rating", "Final rating", "number", lambda c: F.final_rating, g, groupable=True, decimals=0),
        Field("potential", "Potential", "text", lambda c: F.potential, g, options=("low", "medium", "high")),
        Field("released", "Released", "bool", lambda c: _b(F.released_at.isnot(None)), g),
        Field("acknowledged", "Acknowledged", "bool", lambda c: _b(F.ack_at.isnot(None)), g),
        Field("disagreed", "Disagreed", "bool", lambda c: F.disagreed, g),
    ]
    return Dataset("reviews", "Performance reviews", "One row per review form (Phase 15 B).", ReviewForm,
                   lambda c: F.employee_id, fields,
                   ["employee_name", "cycle", "status", "overall_score", "final_rating"],
                   [{"field": "period_end", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   joins=lambda c, stmt: stmt.join(ReviewCycle, ReviewCycle.id == F.cycle_id), area="performance")


def _helpdesk() -> Dataset:
    T = HelpTicket
    g = "Ticket"
    fields = _person_fields("Raised by") + [
        Field("number", "Ticket", "text", lambda c: T.number, g, groupable=False),
        Field("subject", "Subject", "text", lambda c: T.subject, g, groupable=False),
        Field("category", "Category", "text", lambda c: HelpCategory.name, g),
        Field("status", "Status", "text", lambda c: T.status, g, options=TICKET_STATUSES),
        Field("open", "Open", "bool", lambda c: _b(T.status.in_(TICKET_ACTIVE)), g),
        Field("priority", "Priority", "text", lambda c: T.priority, g, options=PRIORITIES),
        Field("assignee", "Assigned to", "text", lambda c: c.Asg.name, g),
        Field("created_on", "Raised on", "date", lambda c: c.day(T.created_at), g),
        Field("resolved_on", "Resolved on", "date", lambda c: c.day(T.resolved_at), g),
        Field("hours_to_resolve", "Hours to resolve", "number", lambda c: c.hours_between(T.created_at, T.resolved_at), g),
        Field("response_breached", "First reply late", "bool", lambda c: T.response_breached, g),
        Field("resolution_breached", "Resolution late", "bool", lambda c: T.resolution_breached, g),
        Field("reopened", "Times reopened", "number", lambda c: T.reopened, g, decimals=0),
        Field("rating", "Rating", "number", lambda c: T.rating, g, groupable=True, decimals=0),
    ]

    def joins(c, stmt):
        return (stmt.join(HelpCategory, HelpCategory.id == T.category_id)
                .outerjoin(c.Asg, c.Asg.id == T.assignee_id))

    return Dataset("helpdesk", "Helpdesk tickets", "One row per ticket. Grievances (confidential categories) are "
                   "never in reports.", HelpTicket, lambda c: T.employee_id, fields,
                   ["number", "subject", "category", "status", "employee_name", "created_on"],
                   [{"field": "created_on", "dir": "desc"}], joins=joins,
                   where=lambda c: HelpCategory.confidential == False,  # noqa: E712
                   area="helpdesk", hr_only=True)


def _build_catalogue() -> dict[str, Dataset]:
    from app.services import report_datasets   # 35 A: the other datasets (it imports Field / Dataset from here)
    out = {}
    for ds in (_employees(), _attendance(), _leave(), _payroll(), _expenses(), _assets(), _reviews(), _helpdesk(),
               *report_datasets.extra_datasets()):
        ds.by_key = {f.key: f for f in ds.fields}
        assert len(ds.by_key) == len(ds.fields), ds.key
        out[ds.key] = ds
    return out


CATALOGUE: dict[str, Dataset] = _build_catalogue()


# ─────────────────────────────────────────────────────────────── ready-made templates

def _flt(fld, op, value=None):
    return {"field": fld, "op": op, **({} if value is None else {"value": value})}


TEMPLATES = [
    {"key": "headcount", "name": "Headcount by department and site",
     "description": "People employed now, counted by department and site.",
     "definition": {"dataset": "employees", "filters": [_flt("employee_active", "is", True)],
                    "group_by": [{"field": "department"}, {"field": "site"}], "aggregates": [{"fn": "count"}],
                    "sort": [{"field": "department", "dir": "asc"}, {"field": "site", "dir": "asc"}]}},
    {"key": "joiners_leavers", "name": "Joiners and leavers this month",
     "description": "Everyone who joined this month or whose last working day is this month.",
     "definition": {"dataset": "employees", "match": "any",
                    "fields": ["employee_name", "employee_code", "department", "site", "join_date",
                               "last_working_day", "employment_status"],
                    "filters": [_flt("join_date", "relative", "this_month"),
                                _flt("last_working_day", "relative", "this_month")],
                    "sort": [{"field": "join_date", "dir": "asc"}]}},
    {"key": "late_by_department", "name": "Late arrivals last month by department",
     "description": "Late days and the people late, by department, for last month.",
     "definition": {"dataset": "attendance",
                    "filters": [_flt("date", "relative", "last_month"), _flt("late", "is", True)],
                    "group_by": [{"field": "department"}],
                    "aggregates": [{"fn": "count"}, {"fn": "count_distinct", "field": "employee_id"}],
                    "sort": [{"field": "count", "dir": "desc"}]}},
    {"key": "overtime_by_site", "name": "Overtime hours by site",
     "description": "Overtime worked last month, by site.",
     "definition": {"dataset": "attendance",
                    "filters": [_flt("date", "relative", "last_month"), _flt("overtime_minutes", "gt", 0)],
                    "group_by": [{"field": "site"}],
                    "aggregates": [{"fn": "sum", "field": "overtime_hours"}, {"fn": "count"}],
                    "sort": [{"field": "sum__overtime_hours", "dir": "desc"}]}},
    {"key": "leave_by_type", "name": "Leave taken by type",
     "description": "Approved leave days this year, by leave type.",
     "definition": {"dataset": "leave",
                    "filters": [_flt("status", "in", ["approved"]), _flt("start_date", "relative", "this_year")],
                    "group_by": [{"field": "leave_type"}],
                    "aggregates": [{"fn": "sum", "field": "days"}, {"fn": "count"}],
                    "sort": [{"field": "sum__days", "dir": "desc"}]}},
    {"key": "payroll_cost", "name": "Payroll cost by department",
     "description": "Last month's gross and net pay by department, per currency. Pay: HR only.",
     "definition": {"dataset": "payroll", "filters": [_flt("pay_month", "relative", "last_month")],
                    "group_by": [{"field": "department"}, {"field": "currency"}],
                    "aggregates": [{"fn": "sum", "field": "gross"}, {"fn": "sum", "field": "net"}, {"fn": "count"}],
                    "sort": [{"field": "department", "dir": "asc"}]}},
    {"key": "open_tickets", "name": "Open helpdesk tickets by category",
     "description": "Tickets still open, waiting or in progress, by category.",
     "definition": {"dataset": "helpdesk", "filters": [_flt("open", "is", True)],
                    "group_by": [{"field": "category"}], "aggregates": [{"fn": "count"}],
                    "sort": [{"field": "count", "dir": "desc"}]}},
]
TEMPLATE_BY_KEY = {t["key"]: t for t in TEMPLATES}


# ─────────────────────────────────────────────────────────────── validating a definition

def agg_key(a: dict) -> str:
    return a["fn"] if a.get("field") is None else f"{a['fn']}__{a['field']}"


def group_key(g: dict) -> str:
    return g["field"] if g.get("bucket") in (None, "day") else f"{g['field']}__{g['bucket']}"


def _parse_date(v):
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def _number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        if isinstance(v, str):
            try:
                return float(v)
            except ValueError:
                return None
        return None
    return float(v)


def _check_value(f: Field, op: str, value, loc: list, errors: list) -> Any:
    """The filter's value, typed (dates as ISO strings in the stored definition)."""
    if op in NO_VALUE_OPS:
        return None
    if f.type == "bool":
        if not isinstance(value, bool):
            errors.append((loc, "Pick yes or no"))
        return value
    if f.type == "number":
        if op == "between":
            if not isinstance(value, list) or len(value) != 2 or None in [_number(x) for x in value]:
                errors.append((loc, "Give two numbers: from and to"))
                return None
            a, b = _number(value[0]), _number(value[1])
            if a > b:
                errors.append((loc, "The first number must not be more than the second"))
            return [a, b]
        n = _number(value)
        if n is None:
            errors.append((loc, "Give a number"))
        return n
    if f.type == "date":
        if op == "relative":
            if value not in RELATIVE:
                errors.append((loc, f"Pick a period: {', '.join(RELATIVE.values())}"))
            return value
        if op == "between":
            if not isinstance(value, list) or len(value) != 2:
                errors.append((loc, "Give two dates: from and to"))
                return None
            a, b = _parse_date(value[0]), _parse_date(value[1])
            if a is None or b is None:
                errors.append((loc, "Give two dates as YYYY-MM-DD"))
                return None
            if a > b:
                errors.append((loc, "The start date is after the end date"))
            return [a.isoformat(), b.isoformat()]
        d = _parse_date(value)
        if d is None:
            errors.append((loc, "Give a date as YYYY-MM-DD"))
            return None
        return d.isoformat()
    # text
    if op in ("in", "not_in"):
        if not isinstance(value, list) or not value or len(value) > 200 or not all(isinstance(x, str) for x in value):
            errors.append((loc, "Pick at least one value"))
            return None
        vals = [x.strip()[:200] for x in value if x.strip()]
        if not vals:
            errors.append((loc, "Pick at least one value"))
        if f.options:
            bad = [x for x in vals if x not in f.options]
            if bad:
                errors.append((loc, f"Not a value of {f.label}: {', '.join(bad[:5])}"))
        return vals
    if not isinstance(value, str) or not value.strip():
        errors.append((loc, "Type the text to look for"))
        return None
    if len(value) > 200:
        errors.append((loc, "At most 200 characters"))
    return value.strip()[:200]


def validate(definition) -> dict:
    """The definition checked against the catalogue and normalised, or a 422 naming each problem
    (loc: definition.<part>.<index>). Nothing unknown survives: no dataset, field, operator, function,
    bucket or direction that isn't in the code."""
    base = ["definition"]
    if not isinstance(definition, dict):
        raise _err(base, "The report definition is missing")
    errors: list[tuple[list, str]] = []
    ds = CATALOGUE.get(definition.get("dataset")) if isinstance(definition.get("dataset"), str) else None
    if ds is None:
        raise _err(base + ["dataset"], "Pick a dataset" if not definition.get("dataset") else
                   f"Unknown dataset '{str(definition.get('dataset'))[:40]}'")

    def known(key, loc):
        if not isinstance(key, str) or key not in ds.by_key:
            errors.append((loc, f"Unknown field '{str(key)[:40]}' for {ds.label}: it may have been removed. "
                                "Pick another." if key else "Pick a field"))
            return None
        return ds.by_key[key]

    def as_list(name, cap):
        v = definition.get(name) or []
        if not isinstance(v, list):
            errors.append((base + [name], "Must be a list"))
            return []
        if len(v) > cap:
            errors.append((base + [name], f"At most {cap}"))
            return v[:cap]
        return v

    out: dict = {"dataset": ds.key}

    # group-by
    groups = []
    for i, g in enumerate(as_list("group_by", MAX_GROUPS)):
        loc = base + ["group_by", i]
        g = g if isinstance(g, dict) else {"field": g}
        f = known(g.get("field"), loc)
        if f is None:
            continue
        if not f.can_group:
            errors.append((loc, f"{f.label} can't be grouped by"))
            continue
        bucket = g.get("bucket")
        if bucket is not None and (f.type != "date" or bucket not in BUCKETS):
            errors.append((loc, "Group dates by day, month or year" if f.type == "date" else
                           f"{f.label} can't be grouped by {str(bucket)[:20]}"))
            continue
        item = {"field": f.key, **({"bucket": bucket} if bucket and bucket != "day" else {})}
        if group_key(item) in [group_key(x) for x in groups]:
            errors.append((loc, f"{f.label} is already a group"))
            continue
        groups.append(item)
    out["group_by"] = groups

    # aggregates
    aggs = []
    for i, a in enumerate(as_list("aggregates", MAX_AGGREGATES)):
        loc = base + ["aggregates", i]
        if not isinstance(a, dict) or a.get("fn") not in AGGREGATES:
            errors.append((loc, f"Pick one of: {', '.join(AGGREGATES.values())}"))
            continue
        fn, key = a["fn"], a.get("field")
        if fn == "count" and key in (None, ""):
            item = {"fn": "count"}
        else:
            f = known(key, loc)
            if f is None:
                continue
            if fn in ("sum", "avg") and f.type != "number":
                errors.append((loc, f"{AGGREGATES[fn]} needs a number field; {f.label} isn't one"))
                continue
            if fn in ("min", "max") and f.type not in ("number", "date"):
                errors.append((loc, f"{AGGREGATES[fn]} needs a number or a date; {f.label} isn't one"))
                continue
            item = {"fn": fn, "field": f.key}
        if agg_key(item) in [agg_key(x) for x in aggs]:
            errors.append((loc, "This summary is there already"))
            continue
        aggs.append(item)
    if groups and not aggs:
        aggs = [{"fn": "count"}]
    out["aggregates"] = aggs

    # fields (columns, without a group-by / summary)
    cols = []
    for i, key in enumerate(as_list("fields", MAX_FIELDS)):
        f = known(key, base + ["fields", i])
        if f is not None and f.key not in cols:
            cols.append(f.key)
    if not groups and not aggs and not cols:
        errors.append((base + ["fields"], "Pick at least one field"))
    out["fields"] = [] if (groups or aggs) else cols

    # filters
    match = definition.get("match") or "all"
    if match not in ("all", "any"):
        errors.append((base + ["match"], "Match all or any of the filters"))
    out["match"] = match if match in ("all", "any") else "all"
    flts = []
    for i, x in enumerate(as_list("filters", MAX_FILTERS)):
        loc = base + ["filters", i]
        if not isinstance(x, dict):
            errors.append((loc, "Not a filter"))
            continue
        f = known(x.get("field"), loc)
        if f is None:
            continue
        if not f.filterable:
            errors.append((loc, f"{f.label} can't be filtered"))
            continue
        op = x.get("op")
        if op not in OPS[f.type]:
            errors.append((loc, f"{f.label} can be filtered by: "
                                f"{', '.join(OP_LABELS[o] for o in OPS[f.type])}"))
            continue
        before = len(errors)
        value = _check_value(f, op, x.get("value"), loc, errors)
        if len(errors) == before:
            flts.append({"field": f.key, "op": op, **({} if op in NO_VALUE_OPS else {"value": value})})
    out["filters"] = flts

    # sort: a column of the result
    if groups or aggs:
        column_keys = [group_key(g) for g in groups] + [agg_key(a) for a in aggs]
    else:
        column_keys = cols
    if not errors:      # 35 A: formulas, a joined dataset, pivot, totals, chart
        column_keys = column_keys + report_engine.check(sys.modules[__name__], definition, ds, out, errors)
    sorts = []
    for i, s in enumerate(as_list("sort", MAX_SORT)):
        loc = base + ["sort", i]
        if not isinstance(s, dict) or s.get("field") not in column_keys:
            errors.append((loc, "Sort by one of the report's columns"))
            continue
        d = s.get("dir") or "asc"
        if d not in ("asc", "desc"):
            errors.append((loc, "Sort up or down"))
            continue
        sorts.append({"field": s["field"], "dir": d})
    out["sort"] = sorts

    limit = definition.get("limit")
    if limit not in (None, ""):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= ROW_CAP:
            errors.append((base + ["limit"], f"A limit from 1 to {ROW_CAP:,}"))
            limit = None
    out["limit"] = limit or None
    if errors:
        raise _errs(errors)
    return out


# ─────────────────────────────────────────────────────────────── who may do what

def hr_role_of(user) -> str | None:
    try:
        from app.core.permissions import hr_role_of as real
        return real(user)
    except (ImportError, AttributeError):
        return ("full" if not getattr(user, "hr_role", None) else user.hr_role) if user.role == "admin" else None


def _area_allowed(user, area: str | None) -> bool:
    if area is None:
        return True
    try:
        from app.core.permissions import hr_area_allowed
        return hr_area_allowed(user, area)
    except (ImportError, AttributeError):
        return True


def can_run_any(user) -> bool:
    """Build and preview any definition, export it (HR, auditors too)."""
    return getattr(user, "role", None) == "admin"


def can_build(user) -> bool:
    """Save, share and schedule: HR other than an auditor."""
    return can_run_any(user) and hr_role_of(user) != "auditor"


def can_open(user, report: SavedReport) -> bool:
    if report.owner_id == user.id or user.id in (report.shared_with or []):
        return True
    return bool(report.share_all_hr and user.role == "admin")


# 28 K: the area a custom HR role needs for each dataset
_ROLE_AREA = {"employees": "employees", "attendance": "attendance", "leave": "leave", "leave_balances": "leave", "team_metrics": "reports",
              "payroll": "payroll",
              "expenses": "expenses", "assets": "gate_assets", "reviews": "performance", "helpdesk": "helpdesk"}
_ROLE_AREA["movements"] = "joining"                 # §78: joiners, leavers and job changes


def dataset_allowed(user, ds: Dataset, team: bool) -> str | None:
    """Why this viewer can't use the dataset, or None."""
    if team and ds.hr_only:
        return f"The {ds.label} dataset is for HR only."
    if not team and not _area_allowed(user, ds.area):
        return f"Your HR access doesn't include {ds.label.lower()}."
    if not team and hr_role_of(user) == "custom":
        from app.core.permissions import area_level
        if area_level(user, _ROLE_AREA.get(ds.key, "")) == "none":
            return f"Your HR role doesn't include {ds.label.lower()}."
    return None


# ─────────────────────────────────────────────────────────────── field security (17 C)

def _fs():
    try:
        from app.services import field_security
        return field_security
    except ImportError:
        return None


def _can_see(db: Session, viewer, key: str, subject_id) -> bool:
    fs = _fs()
    try:
        if fs is None:
            raise AttributeError
        return bool(fs.can_see(db, viewer, key, subject_id))
    except (ImportError, AttributeError):
        return hr_role_of(viewer) == "full" or (subject_id is not None and subject_id == viewer.id)
    except Exception:   # noqa: BLE001  a broken rule hides, never shows
        return False


def _mask(key: str, value):
    fs = _fs()
    try:
        if fs is None:
            raise AttributeError
        return fs.mask(key, value)
    except Exception:   # noqa: BLE001
        return None if value is None else "••••"


class _Seer:
    """can_see, asked once per (field, person) in a run."""

    def __init__(self, db, viewer):
        self.db, self.viewer, self.cache = db, viewer, {}

    def __call__(self, key, sid) -> bool:
        k = (key, sid)
        if k not in self.cache:
            self.cache[k] = _can_see(self.db, self.viewer, key, sid)
        return self.cache[k]


# ─────────────────────────────────────────────────────────────── compiling

def period(name: str, today: date) -> tuple[date, date]:
    """A relative period's first and last day."""
    if name == "today":
        return today, today
    if name == "yesterday":
        d = today - timedelta(days=1)
        return d, d
    if name in ("this_week", "last_week"):
        monday = today - timedelta(days=today.weekday() + (7 if name == "last_week" else 0))
        return monday, monday + timedelta(days=6)
    if name in ("this_month", "last_month"):
        first = today.replace(day=1)
        if name == "last_month":
            first = (first - timedelta(days=1)).replace(day=1)
        nxt = (first + timedelta(days=32)).replace(day=1)
        return first, nxt - timedelta(days=1)
    if name in ("this_quarter", "last_quarter"):
        q0 = (today.month - 1) // 3 * 3 + 1
        first = date(today.year, q0, 1)
        if name == "last_quarter":
            first = date(first.year - 1, 10, 1) if q0 == 1 else date(first.year, q0 - 3, 1)
        nxt = date(first.year + (first.month + 3 > 12), (first.month + 3 - 1) % 12 + 1, 1)
        return first, nxt - timedelta(days=1)
    if name == "this_year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if name == "last_year":
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if name == "next_30_days":
        return today, today + timedelta(days=29)
    days = {"last_7_days": 7, "last_30_days": 30, "last_90_days": 90}[name]
    return today - timedelta(days=days - 1), today


def _condition(ctx: Ctx, f: Field, flt: dict):
    col, op, v = f.expr(ctx), flt["op"], flt.get("value")
    if op == "is_empty":
        return or_(col.is_(None), col == "") if f.type == "text" else col.is_(None)
    if op == "not_empty":
        return and_(col.isnot(None), col != "") if f.type == "text" else col.isnot(None)
    if f.type == "bool":
        return col == True if v else or_(col == False, col.is_(None))  # noqa: E712
    if f.type == "date":
        if op == "relative":
            a, b = period(v, ctx.today)
            return and_(col >= a, col <= b)
        if op == "between":
            return and_(col >= date.fromisoformat(v[0]), col <= date.fromisoformat(v[1]))
        d = date.fromisoformat(v)
        return {"on": col == d, "before": col < d, "after": col > d}[op]
    if f.type == "number":
        if op == "between":
            return and_(col >= v[0], col <= v[1])
        return {"eq": col == v, "ne": col != v, "gt": col > v, "gte": col >= v, "lt": col < v, "lte": col <= v}[op]
    # text
    if op == "contains":
        return func.lower(col).contains(v.lower(), autoescape=True)
    if op == "not_contains":
        return or_(col.is_(None), ~func.lower(col).contains(v.lower(), autoescape=True))
    if op == "eq":
        return col == v
    if op == "ne":
        return or_(col.is_(None), col != v)
    if op == "in":
        return col.in_(v)
    return or_(col.is_(None), col.notin_(v))


@dataclass
class Audience:
    """Whose rows: HR's scope (entity ids), or a manager's team."""
    viewer: Employee
    team: bool
    scope_ids: set | None = None         # HR limited to some entities: the people they see
    scope_locs: set | None = None
    team_ids: list | None = None


def audience(db: Session, viewer: Employee, report: SavedReport | None = None) -> Audience:
    if can_run_any(viewer):
        from app.services import org_scope
        scope = org_scope.compute(db, viewer)
        return Audience(viewer, False, set(scope.employee_ids) if scope else None,
                        set(scope.location_ids) if scope else None)
    if report is not None and can_open(viewer, report):
        from app.core.dependencies import team_member_ids
        return Audience(viewer, True, team_ids=list(team_member_ids(viewer, db)))
    raise HTTPException(403, "Only HR builds reports. A manager can run a report HR has shared with them.")


def _base(ctx: Ctx, ds: Dataset, aud: Audience, cols: list, filters: list, match: str):
    """SELECT cols FROM the dataset, the person joins, its fixed rule, the viewer's rows and the filters."""
    stmt = select(*cols)
    E = Employee
    if ds.link is None:
        stmt = stmt.select_from(E)
    else:
        stmt = stmt.select_from(ds.model)
        cond = E.id == ds.link(ctx)
        stmt = stmt.outerjoin(E, cond) if ds.outer else stmt.join(E, cond)
    site = ctx.L.id == (func.coalesce(E.location_id, ctx.default_loc_id) if ctx.default_loc_id else E.location_id)
    stmt = stmt.outerjoin(ctx.L, and_(E.id.isnot(None), site) if ds.outer else site)
    ent = ctx.Ent.id == (func.coalesce(ctx.L.entity_id, ctx.default_ent_id) if ctx.default_ent_id else ctx.L.entity_id)
    stmt = (stmt.outerjoin(ctx.Ent, and_(ctx.L.id.isnot(None), ent) if ds.outer else ent)
            .outerjoin(ctx.M, ctx.M.id == E.reporting_manager_id)
            .outerjoin(ctx.Ag, ctx.Ag.id == E.agency_id))
    if ds.joins:
        stmt = ds.joins(ctx, stmt)
    if ds.where:
        stmt = stmt.where(ds.where(ctx))
    if aud.team:
        stmt = stmt.where(E.id.in_(aud.team_ids or [-1]))
    elif aud.scope_ids is not None:
        mine = E.id.in_(sorted(aud.scope_ids) or [-1])
        if ds.outer and ds.unowned is not None:      # e.g. an asset in stock: one at their sites
            mine = or_(mine, ds.unowned(ctx, sorted(aud.scope_locs or []) or [-1]))
        stmt = stmt.where(mine)
    if filters:
        conds = [_condition(ctx, ds.by_key[x["field"]], x) for x in filters]
        stmt = stmt.where(and_(*conds) if match == "all" else or_(*conds))
    return stmt


@dataclass
class Column:
    key: str
    label: str
    type: str
    decimals: int = 2
    masked: bool = False


@dataclass
class Result:
    dataset: str
    columns: list[Column]
    rows: list[list]
    total: int
    limit: int
    capped: bool
    masked: list[str]
    grouped: bool

    def json_rows(self) -> list[list]:
        return [[_json(v) for v in r] for r in self.rows]


def _json(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def _out(col: Column, v):
    if v is None:
        return None
    if col.type == "bool":
        return bool(v)
    if col.type == "number":
        if isinstance(v, (int, float)):
            return int(round(v)) if col.decimals == 0 else round(float(v), col.decimals)
        return v
    if col.type == "date":
        if isinstance(v, datetime):
            return v.date()
        return _parse_date(v) if isinstance(v, str) else v
    if col.type == "time":
        if isinstance(v, datetime):
            return v.strftime("%H:%M")
        if isinstance(v, str):
            return v[11:16] if len(v) >= 16 else v
        return str(v)
    return v if isinstance(v, str) else str(v)


def _sensitive_uses(ds: Dataset, d: dict) -> list[tuple[list, Field, str]]:
    """Sensitive fields the answer would depend on (not just show): grouped, summed, filtered, sorted."""
    out = []
    for i, g in enumerate(d["group_by"]):
        f = ds.by_key[g["field"]]
        if f.sensitive:
            out.append((["definition", "group_by", i], f, "group by"))
    for i, a in enumerate(d["aggregates"]):
        f = ds.by_key.get(a.get("field") or "")
        if f is not None and f.sensitive:
            out.append((["definition", "aggregates", i], f, "add up or count"))
    for i, x in enumerate(d["filters"]):
        f = ds.by_key[x["field"]]
        if f.sensitive:
            out.append((["definition", "filters", i], f, "filter by"))
    for i, s in enumerate(d["sort"]):
        f = ds.by_key.get(s["field"])
        if f is not None and f.sensitive:
            out.append((["definition", "sort", i], f, "sort by"))
    return out


def execute(db: Session, viewer: Employee, definition, *, report: SavedReport | None = None,
            preview: bool = False, today: date | None = None, aud: Audience | None = None) -> Result:
    """Run a definition for this viewer: the first PREVIEW_ROWS rows (preview) or all of them up to the
    limit (at most ROW_CAP), the total, and which columns were masked. Formulas, a joined second dataset,
    a pivot and totals are worked out after the SQL (report_engine)."""
    d = validate(definition)
    if not report_engine.needs_post(d):
        res = execute_sql(db, viewer, d, report=report, preview=preview, today=today, aud=aud)
        res.totals = None
        return res
    aud = aud or audience(db, viewer, report)
    today = today or location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    return report_engine.post(sys.modules[__name__], db, viewer, d, report=report, preview=preview, today=today,
                              aud=aud)


def execute_sql(db: Session, viewer: Employee, definition, *, report: SavedReport | None = None,
                preview: bool = False, today: date | None = None, aud: Audience | None = None) -> Result:
    """The SQL part of a definition (no formulas / join / pivot / totals)."""
    d = validate(definition)
    ds = CATALOGUE[d["dataset"]]
    aud = aud or audience(db, viewer, report)
    why = dataset_allowed(viewer, ds, aud.team)
    if why:
        raise HTTPException(403, why)
    ctx = Ctx(db, today or location_service.now_in(location_service.FALLBACK_TIMEZONE).date())
    ctx.viewer = viewer
    seer = _Seer(db, viewer)

    # 1. a sensitive field the answer depends on: the viewer must see it for everyone the report covers
    uses = _sensitive_uses(ds, d)
    if uses:
        # the role decides first (subject None); else each person the report covers, before any filter on the
        # sensitive field itself (else who is left out would give it away)
        blind = {f.sensitive for _, f, _ in uses if not seer(f.sensitive, None)}
        hidden = set()
        if blind:
            safe = [x for x in d["filters"] if not ds.by_key[x["field"]].sensitive] if d["match"] == "all" else []
            ids = [sid for sid in db.execute(_base(ctx, ds, aud, [Employee.id.label("sid")], safe, "all")
                                              .distinct()).scalars() if sid is not None]
            hidden = {k for k in blind if any(not seer(k, sid) for sid in ids)}
        problems = [(loc, f"You can't see {f.label} for everyone in this report, so it can't be used to "
                          f"{verb}. Remove it, or show it as a column (it is masked where hidden).")
                    for loc, f, verb in uses if f.sensitive in hidden]
        if problems:
            raise _errs(problems)

    limit = min(d["limit"] or ROW_CAP, ROW_CAP)
    take = min(PREVIEW_ROWS, limit) if preview else limit
    grouped = bool(d["group_by"] or d["aggregates"])

    if grouped:
        columns, sel, order_map = [], [], {}
        group_exprs = []
        for g in d["group_by"]:
            f = ds.by_key[g["field"]]
            bucket = g.get("bucket")
            expr = ctx.bucket(f.expr(ctx), bucket) if bucket in ("month", "year") else f.expr(ctx)
            key = group_key(g)
            label = f"{f.label} ({bucket})" if bucket in ("month", "year") else f.label
            col = Column(key, label, "text" if bucket in ("month", "year") else f.type, f.decimals)
            lab = expr.label(f"g{len(group_exprs)}")
            group_exprs.append(lab)
            sel.append(lab)
            columns.append(col)
            order_map[key] = lab
        for i, a in enumerate(d["aggregates"]):
            f = ds.by_key.get(a.get("field") or "")
            fn = a["fn"]
            if fn == "count":
                expr = func.count() if f is None else func.count(f.expr(ctx))
                col = Column(agg_key(a), "Count" if f is None else f"Count of {f.label}", "number", 0)
            elif fn == "count_distinct":
                expr = func.count(func.distinct(f.expr(ctx)))
                col = Column(agg_key(a), f"{AGGREGATES[fn]} {f.label}", "number", 0)
            else:
                inner = f.expr(ctx)
                expr = {"sum": func.sum, "avg": func.avg, "min": func.min, "max": func.max}[fn](inner)
                col = Column(agg_key(a), f"{AGGREGATES[fn]} {f.label}", f.type if fn in ("min", "max") else "number",
                             f.decimals if fn != "avg" else max(f.decimals, 1))
            lab = expr.label(f"a{i}")
            sel.append(lab)
            columns.append(col)
            order_map[col.key] = lab
        stmt = _base(ctx, ds, aud, sel, d["filters"], d["match"])
        if group_exprs:
            # by position, and ORDER BY the labels: the same expression twice with its own bound values
            # (a CASE's words, a date format) is not "the same" to every database
            stmt = stmt.group_by(*[literal_column(str(i + 1)) for i in range(len(group_exprs))])
        total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
        order = [(order_map[s["field"]].desc() if s["dir"] == "desc" else order_map[s["field"]].asc())
                 for s in d["sort"]]
        order += [e.asc() for e in group_exprs]
        stmt = stmt.order_by(*order).limit(take)
        rows = [[_out(c, v) for c, v in zip(columns, r)] for r in db.execute(stmt).all()]
        return Result(ds.key, columns, rows, int(total), limit, total > ROW_CAP and limit == ROW_CAP, [], True)

    fields = [ds.by_key[k] for k in d["fields"]]
    columns = [Column(f.key, f.label, f.type, f.decimals) for f in fields]
    sel = [f.expr(ctx).label(f"c{i}") for i, f in enumerate(fields)] + [Employee.id.label("sid")]
    stmt = _base(ctx, ds, aud, sel, d["filters"], d["match"])
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    sorts = d["sort"] or [s for s in ds.default_sort if s["field"] in ds.by_key]
    order = [(ds.by_key[s["field"]].expr(ctx).desc() if s["dir"] == "desc" else ds.by_key[s["field"]].expr(ctx).asc())
             for s in sorts]
    order.append(ds.model.id.asc())
    stmt = stmt.order_by(*order).limit(take)
    rows, masked = [], set()
    sens = [(i, f) for i, f in enumerate(fields) if f.sensitive]
    for r in db.execute(stmt).all():
        sid = r[-1]
        row = [_out(c, v) for c, v in zip(columns, r[:-1])]
        for i, f in sens:
            if row[i] is not None and not seer(f.sensitive, sid):
                row[i] = _mask(f.sensitive, row[i])
                masked.add(f.key)
        rows.append(row)
    for c in columns:
        c.masked = c.key in masked
    return Result(ds.key, columns, rows, int(total), limit, total > ROW_CAP and limit == ROW_CAP, sorted(masked),
                  False)


# ─────────────────────────────────────────────────────────────── the catalogue and results as JSON

def _options(db: Session, kind: str) -> list[str]:
    if kind == "department":
        q = (db.query(Employee.department).filter(Employee.department.isnot(None), Employee.department != "")
             .distinct())
        return sorted({r[0] for r in q})
    if kind == "site":
        return sorted(r[0] for r in db.query(Location.name).filter(Location.is_active == True))  # noqa: E712
    if kind == "leave_type":
        from app.services import leave_types
        return list(leave_types.catalog(db))
    return sorted(r[0] for r in db.query(LegalEntity.name).filter(LegalEntity.is_active == True))  # noqa: E712


def catalogue_view(db: Session, viewer: Employee) -> dict:
    dyn = {k: _options(db, k) for k in ("department", "site", "entity", "leave_type")}
    out = []
    for ds in CATALOGUE.values():
        why = dataset_allowed(viewer, ds, not can_run_any(viewer))
        out.append({
            "key": ds.key, "label": ds.label, "description": ds.description, "allowed": why is None, "why": why,
            "default_fields": ds.default_fields, "default_sort": ds.default_sort,
            "fields": [{"key": f.key, "label": f.label, "type": f.type, "group": f.group,
                        "sensitive": bool(f.sensitive),
                        "can_see": (not f.sensitive) or _can_see(db, viewer, f.sensitive, None),
                        "can_group": f.can_group, "can_filter": f.filterable, "ops": list(OPS[f.type]),
                        "options": list(f.options) if f.options else (dyn[f.dynamic] if f.dynamic else None)}
                       for f in ds.fields],
        })
    return {"datasets": out, "ops": OP_LABELS, "relative": RELATIVE, "aggregates": AGGREGATES, "buckets": BUCKETS,
            "limits": {"preview": PREVIEW_ROWS, "cap": ROW_CAP, "groups": MAX_GROUPS, "fields": MAX_FIELDS,
                       "filters": MAX_FILTERS, "aggregates": MAX_AGGREGATES, "sort": MAX_SORT},
            "can_build": can_build(viewer), "can_run": can_run_any(viewer)}


def templates_view(viewer: Employee) -> list[dict]:
    out = []
    for t in TEMPLATES:
        ds = CATALOGUE[t["definition"]["dataset"]]
        why = dataset_allowed(viewer, ds, not can_run_any(viewer))
        out.append({**t, "dataset_label": ds.label, "allowed": why is None, "why": why,
                    "sensitive": any(ds.by_key[a["field"]].sensitive for a in t["definition"].get("aggregates", [])
                                     if a.get("field"))})
    return out


def id_columns(res: Result, definition) -> list[tuple[int, str]]:
    """(column index, field-security key) of the ID-number columns (§66 phase 6)."""
    ID_FIELDS = getattr(_fs(), "ID_FIELDS", None) or ()
    if not ID_FIELDS:
        return []
    d = validate(definition)
    main = CATALOGUE[d["dataset"]]
    comb = d.get("combine")
    right = CATALOGUE[comb["definition"]["dataset"]] if comb else None
    out = []
    for i, c in enumerate(res.columns):
        f = (right.by_key.get(c.key[3:]) if right is not None and c.key.startswith("r__") else main.by_key.get(c.key))
        if f is not None and f.sensitive in ID_FIELDS:
            out.append((i, f.sensitive))
    return out


def mask_ids_on_screen(res: Result, definition, db: Session | None = None, viewer=None) -> list[str]:
    """ID numbers are masked on the screen for everyone; with `viewer` (a download) only for those who may not
    see them in full (field_security.may_reveal)."""
    fs = _fs()
    may_reveal = getattr(fs, "may_reveal", lambda *a: False)
    is_masked = getattr(fs, "is_masked", lambda v: False)
    cols = [(i, k) for i, k in id_columns(res, definition) if viewer is None or not may_reveal(db, viewer, k)]
    for row in res.rows:
        for i, key in cols:
            if row[i] is not None and not is_masked(row[i]):
                row[i] = _mask(key, row[i])
    return [res.columns[i].key for i, _ in cols]


def result_view(res: Result, preview: bool) -> dict:
    return {"dataset": res.dataset, "grouped": res.grouped,
            "columns": [{"key": c.key, "label": c.label, "type": c.type, "masked": c.masked} for c in res.columns],
            "rows": res.json_rows(), "total": res.total, "shown": len(res.rows), "limit": res.limit,
            "capped": res.capped, "cap": ROW_CAP, "preview": preview, "masked": res.masked,
            "totals": [_json(v) for v in res.totals] if getattr(res, "totals", None) else None,
            "note": (f"Only the first {ROW_CAP:,} rows: narrow the filters for the rest." if res.capped else None)}


# ─────────────────────────────────────────────────────────────── files

def _cell(v, col: Column, for_csv: bool):
    if v is None:
        return ""
    if col.type == "bool" and isinstance(v, bool):
        return "Yes" if v else "No"
    if for_csv and isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def describe(d: dict) -> str:
    ds = CATALOGUE[d["dataset"]]
    parts = [ds.label]
    for x in d.get("filters", []):
        f = ds.by_key.get(x["field"])
        if f is None:
            continue
        v = x.get("value")
        v = RELATIVE.get(v, v) if x["op"] == "relative" else v
        v = " – ".join(map(str, v)) if isinstance(v, list) and x["op"] == "between" else (
            ", ".join(map(str, v)) if isinstance(v, list) else ("yes" if v is True else "no" if v is False else v))
        parts.append(f"{f.label} {OP_LABELS[x['op']]}{'' if v is None else ' ' + str(v)}")
    joiner = " · " if d.get("match", "all") == "all" else " · any of: "
    return parts[0] + (joiner + "; ".join(parts[1:]) if parts[1:] else "")


def filename_for(name: str, fmt: str, today: date) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "_", name or "").strip("_")[:60] or "report"
    return f"{base}_{today.isoformat()}.{fmt}"


def to_file(res: Result, fmt: str, name: str, definition: dict | None, today: date,
            about: str | None = None) -> tuple[bytes, str, str]:
    """(content, filename, media type) for an Excel, CSV or PDF export (about: a built-in check's line)."""
    headers = [c.label for c in res.columns]
    rows = list(res.rows) + ([res.totals] if getattr(res, "totals", None) else [])
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([excel.csv_safe(h) for h in headers])
        for r in rows:
            w.writerow([excel.csv_safe(_cell(v, c, True)) for v, c in zip(r, res.columns)])   # no formulas
        return ("﻿" + buf.getvalue()).encode("utf-8"), filename_for(name, "csv", today), "text/csv; charset=utf-8"
    what = about if definition is None else describe(validate(definition))
    note = f"{name} · {what} · {res.total:,} rows · made {datetime.now():%d %b %Y %H:%M}"
    if res.capped:
        note += f" · only the first {ROW_CAP:,} rows"
    if res.masked:
        note += " · some values are masked (••••)"
    if fmt == "pdf":
        return (report_engine.pdf_bytes(sys.modules[__name__], res, name, note), filename_for(name, "pdf", today),
                "application/pdf")
    book = excel.Book()
    book.sheet(name[:31] or "Report", headers, [[_cell(v, c, False) for v, c in zip(r, res.columns)] for r in rows],
               note=note)
    return book.bytes(), filename_for(name, "xlsx", today), excel.XLSX


# ─────────────────────────────────────────────────────────────── saved reports

def _clean_text(v, field_name: str, lo: int, hi: int, required=True) -> str | None:
    v = (v or "").strip() if isinstance(v, str) or v is None else None
    if v is None:
        raise _err([field_name], "Must be text")
    if not v:
        if required:
            raise _err([field_name], "Give the report a name")
        return None
    if len(v) < lo or len(v) > hi:
        raise _err([field_name], f"{lo} to {hi} characters")
    return v


def report_view(db: Session, r: SavedReport, viewer: Employee) -> dict:
    owner = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == r.owner_id).first()
    shared = []
    if r.shared_with:
        people = (db.query(Employee).execution_options(skip_scope=True)
                  .filter(Employee.id.in_(r.shared_with)).all())
        by_id = {p.id: p for p in people}
        shared = [{"id": i, "name": by_id[i].name if i in by_id else "Someone", "role": by_id[i].role if i in by_id else None}
                  for i in r.shared_with]
    mine = r.owner_id == viewer.id
    ds = CATALOGUE.get((r.definition or {}).get("dataset"))
    return {"id": r.id, "name": r.name, "description": r.description, "definition": r.definition,
            "dataset": ds.key if ds else (r.definition or {}).get("dataset"),
            "dataset_label": ds.label if ds else "Removed dataset",
            "owner": {"id": r.owner_id, "name": owner.name if owner else None}, "mine": mine,
            "can_edit": mine and can_build(viewer), "template_key": r.template_key,
            "shared_with": shared, "share_all_hr": r.share_all_hr,
            "schedule": {"frequency": r.schedule, "time": r.schedule_time, "format": r.schedule_format,
                         "recipients": r.recipients or [], "recipient_ids": r.recipient_ids or [],
                         "people": _names(db, r.recipient_ids or [])} if (mine or viewer.role == "admin") else None,
            "pinned": _pinned(db, viewer, r), "chart": (r.definition or {}).get("chart"),
            "last_run_at": r.last_run_at.isoformat() + "Z" if r.last_run_at else None,
            "updated_at": r.updated_at.isoformat() + "Z" if r.updated_at else None}


def _pinned(db: Session, viewer: Employee, r: SavedReport) -> bool:
    from app.models.report_builder import ReportPin
    return db.query(ReportPin.id).filter(ReportPin.user_id == viewer.id, ReportPin.report_id == r.id).first() is not None


def _names(db: Session, ids: list) -> list[dict]:
    if not ids:
        return []
    by_id = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids))}
    return [{"id": i, "name": by_id.get(i, "Someone")} for i in ids]


def visible_reports(db: Session, viewer: Employee) -> list[SavedReport]:
    rows = db.query(SavedReport).order_by(SavedReport.name, SavedReport.id).all()
    return [r for r in rows if can_open(viewer, r)]


def get_report(db: Session, viewer: Employee, report_id: int) -> SavedReport:
    r = db.get(SavedReport, report_id)
    if r is None or not can_open(viewer, r):
        raise HTTPException(404, "Report not found")
    return r


def _own(viewer: Employee, r: SavedReport) -> None:
    if not can_build(viewer):
        raise HTTPException(403, "Your HR access is read only: you can run and export reports, not save them."
                            if can_run_any(viewer) else "Only HR saves reports.")
    if r.owner_id != viewer.id:
        raise HTTPException(403, "Only the person who made this report can change it. Save a copy instead.")


def create_report(db: Session, viewer: Employee, *, name, description=None, definition=None,
                  template_key=None) -> SavedReport:
    if not can_build(viewer):
        raise HTTPException(403, "Your HR access is read only: you can run and export reports, not save them."
                            if can_run_any(viewer) else "Only HR saves reports.")
    d = validate(definition)
    why = dataset_allowed(viewer, CATALOGUE[d["dataset"]], False)
    if why:
        raise HTTPException(403, why)
    r = SavedReport(name=_clean_text(name, "name", 2, 120), description=_clean_text(description, "description", 0, 500,
                                                                                     required=False),
                    definition=d, owner_id=viewer.id, shared_with=[], share_all_hr=False,
                    template_key=template_key if template_key in TEMPLATE_BY_KEY else None,
                    schedule="none", recipients=[])
    db.add(r)
    db.commit()
    db.refresh(r)
    return r


def update_report(db: Session, viewer: Employee, r: SavedReport, changes: dict) -> SavedReport:
    _own(viewer, r)
    if "name" in changes:
        r.name = _clean_text(changes["name"], "name", 2, 120)
    if "description" in changes:
        r.description = _clean_text(changes["description"], "description", 0, 500, required=False)
    if "definition" in changes:
        d = validate(changes["definition"])
        why = dataset_allowed(viewer, CATALOGUE[d["dataset"]], False)
        if why:
            raise HTTPException(403, why)
        r.definition = d
    db.commit()
    db.refresh(r)
    return r


def delete_report(db: Session, viewer: Employee, r: SavedReport) -> None:
    _own(viewer, r)
    db.delete(r)
    db.commit()


def share_report(db: Session, viewer: Employee, r: SavedReport, employee_ids: list, all_hr: bool) -> SavedReport:
    """Share with named HR users / managers (a manager sees only their team's rows) and / or every HR user."""
    _own(viewer, r)
    if not isinstance(employee_ids, list) or len(employee_ids) > 100:
        raise _err(["employee_ids"], "At most 100 people")
    ids, errors = [], []
    for i, eid in enumerate(employee_ids):
        if isinstance(eid, bool) or not isinstance(eid, int):
            errors.append((["employee_ids", i], "Not a person"))
            continue
        if eid == viewer.id or eid in ids:
            continue
        p = db.get(Employee, eid)
        if p is None or not p.is_active:
            errors.append((["employee_ids", i], "This person isn't there (or has left)"))
        elif p.role not in ("admin", "manager"):
            errors.append((["employee_ids", i], f"{p.name} isn't HR or a manager: reports are shared with them only"))
        else:
            ids.append(eid)
    if errors:
        raise _errs(errors)
    r.shared_with, r.share_all_hr = ids, bool(all_hr)
    db.commit()
    db.refresh(r)
    return r


def may_email_files(user) -> bool:
    """2026-12-08 sweep: e-mailing a report file is a download: a custom HR role needs its download switch."""
    from app.core.permissions import has_switch
    return hr_role_of(user) != "custom" or has_switch(user, "download")


def outside_recipients(db: Session, emails: list[str]) -> list[str]:
    """The addresses that are neither an active employee's e-mail nor on the company's official domains
    (Sign-in security; none set: employees' e-mails only)."""
    from app.models.employee import NO_EMAIL_DOMAIN
    from app.services.login_security import allowed_domains, domain_of
    if not emails:
        return []
    domains = allowed_domains(db)
    low = {e.lower() for e in emails}
    known = {(x or "").lower() for (x,) in db.query(Employee.email).execution_options(skip_scope=True)
             .filter(func.lower(Employee.email).in_(low), Employee.is_active == True)}  # noqa: E712
    return [e for e in emails if domain_of(e) == NO_EMAIL_DOMAIN
            or (e.lower() not in known and domain_of(e) not in domains)]


def schedule_report(db: Session, viewer: Employee, r: SavedReport, *, frequency, at=None, recipients=None,
                    fmt="xlsx", now: datetime | None = None, recipient_ids=None) -> SavedReport:
    _own(viewer, r)
    if frequency not in FREQUENCIES:
        raise _err(["frequency"], "Pick none, daily, weekly or monthly")
    if frequency != "none" and not may_email_files(viewer):
        raise HTTPException(403, "Your HR role does not let you download files, so it can't schedule reports to be sent")
    if frequency == "none":
        r.schedule, r.schedule_time, r.recipients, r.recipient_ids = "none", None, [], None
        db.commit()
        db.refresh(r)
        return r
    errors = []
    at = (at or "08:00").strip() if isinstance(at, str) or at is None else ""
    if not HHMM.match(at):
        errors.append((["time"], "A time as HH:MM"))
    if fmt not in ("xlsx", "csv", "pdf"):
        errors.append((["format"], "Excel, CSV or PDF"))
    rec = [x.strip() for x in (recipients or []) if isinstance(x, str) and x.strip()]
    ids = list(dict.fromkeys(i for i in (recipient_ids or []) if isinstance(i, int) and not isinstance(i, bool)))
    if len(rec) > MAX_RECIPIENTS or len(ids) > MAX_RECIPIENTS:
        raise _errs([(["recipients"] if len(rec) > MAX_RECIPIENTS else ["recipient_ids"],
                      f"At most {MAX_RECIPIENTS} addresses and {MAX_RECIPIENTS} people")])
    bad = [x for x in rec if not EMAIL.match(x)]
    if bad:
        errors.append((["recipients"], f"Not an e-mail address: {', '.join(bad[:5])}"))
    outside = outside_recipients(db, [x for x in rec if x not in bad])
    if outside:
        errors.append((["recipients"], "Only employees' e-mails or the company's own domains: "
                                       f"{', '.join(outside[:5])}"))
    if ids:
        sane = [i for i in ids if 0 < i <= 2_147_483_647]
        people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
                  .filter(Employee.id.in_(sane or [-1]))}
        # 35 A: each person gets the report run as them (their own rows), so it must be open to them
        cant = [people[i].name if i in people else str(i) for i in ids
                if i not in people or not people[i].is_active or not can_open(people[i], r)]
        if cant:
            errors.append((["recipient_ids"], f"Share the report with them first: {', '.join(cant[:5])}"))
    if not rec and not ids:
        errors.append((["recipients"], "Add at least one e-mail address or person"))
    if errors:
        raise _errs(errors)
    r.schedule, r.schedule_time, r.schedule_format = frequency, at, fmt
    r.recipients = list(dict.fromkeys(rec))
    r.recipient_ids = ids or None
    # the first send is the next period's (not one at once for a period already under way)
    r.schedule_last_at = now or location_service.now_in(location_service.FALLBACK_TIMEZONE)
    db.commit()
    db.refresh(r)
    return r


# ─────────────────────────────────────────────────────────────── runs

def log_run(db: Session, *, viewer_id: int | None, report: SavedReport | None, dataset: str, fmt: str, res: Result | None,
            scheduled=False, status="ok", error=None, recipients=None, filename=None, content=None,
            name=None) -> ReportBuilderRun:
    run = ReportBuilderRun(report_id=report.id if report else None,
                           name=(name or (report.name if report else "Unsaved report"))[:120], dataset=dataset,
                           run_by=viewer_id, format=fmt, scheduled=scheduled, rows=res.total if res else 0,
                           capped=res.capped if res else False, status=status, error=error, recipients=recipients,
                           filename=filename, content=content, size=len(content) if content else None)
    db.add(run)
    if report is not None:
        report.last_run_at = datetime.utcnow()
    db.commit()
    db.refresh(run)
    return run


def run_view(db: Session, run: ReportBuilderRun) -> dict:
    who = (db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == run.run_by).first()
           if run.run_by else None)
    return {"id": run.id, "report_id": run.report_id, "name": run.name, "dataset": run.dataset,
            "run_by": {"id": run.run_by, "name": who.name if who else ("Schedule" if run.scheduled else None)},
            "format": run.format, "scheduled": run.scheduled, "rows": run.rows, "capped": run.capped,
            "status": run.status, "error": run.error, "recipients": run.recipients or [], "filename": run.filename,
            "downloadable": run.content is not None, "size": run.size,
            "created_at": run.created_at.isoformat() + "Z" if run.created_at else None}


def runs_for(db: Session, viewer: Employee, report_id: int | None = None, limit: int = 50) -> list[ReportBuilderRun]:
    q = db.query(ReportBuilderRun)
    if report_id is not None:
        q = q.filter(ReportBuilderRun.report_id == report_id)
    if hr_role_of(viewer) not in ("full", "auditor"):
        mine = [r.id for r in db.query(SavedReport.id).filter(SavedReport.owner_id == viewer.id)]
        q = q.filter(or_(ReportBuilderRun.run_by == viewer.id, ReportBuilderRun.report_id.in_(mine or [-1])))
    return q.order_by(ReportBuilderRun.created_at.desc(), ReportBuilderRun.id.desc()).limit(limit).all()


def schedule_start(r: SavedReport, now_local: datetime) -> datetime | None:
    """When this period's send is due (office time): today / this Monday / the 1st, at the schedule's time."""
    if r.schedule not in ("daily", "weekly", "monthly") or not r.schedule_time or not HHMM.match(r.schedule_time):
        return None
    hh, mm = map(int, r.schedule_time.split(":"))
    day = now_local.date()
    if r.schedule == "weekly":
        day = day - timedelta(days=day.weekday())
    elif r.schedule == "monthly":
        day = day.replace(day=1)
    return datetime.combine(day, time(hh, mm))


def send_scheduled(db: Session, r: SavedReport, now_local: datetime) -> ReportBuilderRun:
    """Make a scheduled report as its owner and e-mail it (or keep it to download)."""
    from app.services import central_settings
    from app.services.alert_service import _send_email   # alert_service imports a lot; keep it lazy

    owner = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == r.owner_id).first()
    fmt = r.schedule_format if r.schedule_format in ("xlsx", "csv", "pdf") else "xlsx"
    dataset = (r.definition or {}).get("dataset") or "?"
    recipients = list(r.recipients or [])
    r.schedule_last_at = now_local
    if owner is None or not owner.is_active or not can_run_any(owner):
        return log_run(db, viewer_id=None, report=r, dataset=dataset, fmt=fmt, res=None, scheduled=True,
                       status="failed", error="The report's owner can no longer run reports", recipients=recipients)
    if recipients and not may_email_files(owner):
        return log_run(db, viewer_id=None, report=r, dataset=dataset, fmt=fmt, res=None, scheduled=True,
                       status="failed", error="The report's owner may not download files any more", recipients=recipients)
    outside = outside_recipients(db, recipients)
    recipients = [x for x in recipients if x not in outside]
    try:
        res = execute(db, owner, r.definition, report=r, today=now_local.date())
    except HTTPException as err:
        detail = err.detail if isinstance(err.detail, str) else "; ".join(x.get("msg", "") for x in err.detail)
        return log_run(db, viewer_id=None, report=r, dataset=dataset, fmt=fmt, res=None, scheduled=True,
                       status="failed", error=f"Could not run: {detail}", recipients=recipients)
    content, filename, media = to_file(res, fmt, r.name, r.definition, now_local.date())
    status, error = "not_emailed", None
    told = _tell_people(db, r, fmt, now_local)
    if not recipients:
        status, error = ("ok", None) if told else ("not_emailed", "No recipients")
    elif not central_settings.email_ready(db):
        error = "E-mail (SMTP) is not set up: download it from the report builder"
    else:
        body = (f"<p>The report <b>{_html(r.name)}</b> ({res.total:,} rows) is attached.</p>"
                f"<p style='color:#666'>{_html(describe(validate(r.definition)))}</p>"
                f"<p style='color:#666'>Sent by the HRMS report builder.</p>")
        sent = [x for x in recipients
                if _send_email(x, f"Report: {r.name}", body, attachments=[(filename, content, media.split(";")[0])])]
        if sent:
            status = "emailed"
            if len(sent) < len(recipients):
                error = f"Not delivered to: {', '.join(x for x in recipients if x not in sent)}"
        else:
            status, error = "failed", "The e-mail could not be sent (see the server log)"
    if outside:
        error = (f"{error}; " if error else "") + f"Not sent outside the company: {', '.join(outside[:5])}"
    return log_run(db, viewer_id=None, report=r, dataset=dataset, fmt=fmt, res=res, scheduled=True, status=status,
                   error=error, recipients=recipients, filename=filename, content=content)


def _tell_people(db: Session, r: SavedReport, fmt: str, now_local: datetime) -> int:
    """35 A: each person on the schedule gets the report run as them (their rows, their masking), kept to
    download, and a notification (in the app and on their phone). How many were told."""
    from app.services import notification_service
    told = 0
    ids = r.recipient_ids or []
    people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or [-1]))}
    for pid in ids:
        p = people.get(pid)
        if p is None or not p.is_active or not can_open(p, r):
            continue
        dataset = (r.definition or {}).get("dataset") or "?"
        try:
            res = execute(db, p, r.definition, report=r, today=now_local.date())
            content, filename, _ = to_file(res, fmt, r.name, r.definition, now_local.date())
        except HTTPException as err:
            detail = err.detail if isinstance(err.detail, str) else "; ".join(x.get("msg", "") for x in err.detail)
            log_run(db, viewer_id=pid, report=r, dataset=dataset, fmt=fmt, res=None, scheduled=True,
                    status="failed", error=f"Could not run for {p.name}: {detail}"[:500])
            continue
        run = log_run(db, viewer_id=pid, report=r, dataset=dataset, fmt=fmt, res=res, scheduled=True, status="ok",
                      filename=filename, content=content)
        notification_service.notify(db, pid, f"Report ready: {r.name}", f"{res.total:,} rows. Open it to download.",
                                    category="reports", link=f"/report-builder?run={run.id}", created_by=r.owner_id)
        told += 1
    return told


def _html(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def run_due(db: Session, now: datetime | None = None) -> dict:
    """Send every scheduled report whose period has come (once per day / week / month), as its owner.
    `now` is office (IST) wall-clock time; the scheduler calls this every 5 minutes."""
    now_local = now or location_service.now_in(location_service.FALLBACK_TIMEZONE)
    out = {"due": 0, "emailed": 0, "not_emailed": 0, "failed": 0}
    for r in db.query(SavedReport).filter(SavedReport.schedule != "none").order_by(SavedReport.id).all():
        start = schedule_start(r, now_local)
        if start is None or now_local < start or (r.schedule_last_at is not None and r.schedule_last_at >= start):
            continue
        out["due"] += 1
        try:
            run = send_scheduled(db, r, now_local)
            out[run.status] = out.get(run.status, 0) + 1
        except Exception as err:   # noqa: BLE001  one broken report must not stop the others
            db.rollback()
            r.schedule_last_at = now_local
            db.commit()
            out["failed"] += 1
            print(f"[REPORT BUILDER] {r.name} failed: {err}")
    return out
