"""Roadmap 35 A: the report builder's other datasets (the first eight are in report_builder.py).

Each one is built like those: rows that reach an employee (`link`), the person columns, HR scope. Rows that
may have no person (an applicant, a visitor, a joiner before Day 1) are `outer`, and `unowned` says which of
them a scoped HR still sees (their sites / companies).

salary_lines is one row per payslip line: a UNION ALL of one SELECT per fixed amount column of PayrollRecord
and one per JSON item list, expanded by json_each (SQLite) / json_array_elements (PostgreSQL) through the
small compiled elements below, so the union itself is dialect-free and built once.
"""
from __future__ import annotations

from datetime import datetime, time

from sqlalchemy import (Date, Float, Integer, String, and_, case, cast, column, false, func, literal, literal_column,
                        or_, select, union_all)
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import aliased, registry
from sqlalchemy.sql.functions import FunctionElement

from app.models import exit as exit_m
from app.models import gate as gate_m
from app.models import learning as learn_m
from app.models import recruit as rec_m
from app.models.advance import STATUSES as ADVANCE_STATUSES, SalaryAdvance
from app.models.attendance import AttendanceLog
from app.models.candidate import CANDIDATE_STATUSES, OFFER_STATUSES, OPEN_STATUSES as CANDIDATE_OPEN
from app.models.candidate import SOURCES as CANDIDATE_SOURCES, Candidate, Offer
from app.models.compliance import LOAN_KINDS, EmployeeLoan, EmployeeStatutory, FinalSettlement, LoanRecovery
from app.models.department import Department
from app.models.employee import Employee
from app.models.field import FieldAlert, FieldDay, FieldPlace, FieldVisit
from app.models.journey import KINDS as JOURNEY_KINDS, OWNERS as TASK_OWNERS, STEP_TYPES, TASK_STATUSES
from app.models.journey import Journey, JourneyTask
from app.models.leave import LeaveBalance, LeaveRequest
from app.models.location import Location
from app.models.org import (ID_DOCUMENT_CATEGORY, ID_DOCUMENT_KINDS, ID_DOCUMENT_STATUSES, WORK_AUTH_KINDS,
                            EmployeeIdDocument, OvertimeApproval)
from app.models.payroll import PayrollRecord
from app.models.shift import Shift, ShiftAssignment
from app.models.timesheet import CORRECTION_STATUSES, AttendanceCorrection, TimesheetSignoff

# filled from report_builder when the catalogue is built (it imports this module while it loads)
Field = Dataset = _person_fields = _b = _f = None

PAY = "monthly_salary"      # field security's pay rule: every amount of pay
EMPLOYEE_EMPLOYMENT = ("full_time", "part_time", "contract", "intern")

# extra aliases (the Ctx ones are the person's site / entity / manager / agency, an asset's site, an assignee)
_Site = aliased(Location, name="rbx_site")
_By = aliased(Employee, name="rbx_by")
_By2 = aliased(Employee, name="rbx_by2")


# ─────────────────────────────────────────────────────────────── dialect helpers

def _today_dt(c):
    return literal(datetime.combine(c.today, time()))


def _days_until(c, col):
    """Whole days from today to a DATE column (negative: gone by)."""
    if c.dialect == "sqlite":
        return _f(func.julianday(col) - func.julianday(literal(c.today.isoformat())))
    return _f(col - literal(c.today, Date))


def _days_since(c, col):
    """Days from a DATETIME column to today."""
    return c.hours_between(col, _today_dt(c)) / 24.0


def _hhmm(c, col):
    """A TIME column as HH:MM text."""
    if c.dialect == "sqlite":
        return func.substr(col, 1, 5, type_=String)
    return func.to_char(col, "HH24:MI", type_=String)


def _year_of(c, col):
    if c.dialect == "sqlite":
        return cast(func.strftime("%Y", col), Integer)
    return cast(func.extract("year", col), Integer)


def _on_year(c, col, year: int):
    """The date's day and month in `year` (29 Feb: 1 Mar on SQLite, 28 Feb on PostgreSQL)."""
    n = literal(year) - _year_of(c, col)
    if c.dialect == "sqlite":
        return func.date(col, func.printf("%+d years", n), type_=Date)
    return cast(col + func.make_interval(cast(n, Integer)), Date)


def _next_yearly(c, col):
    """When the date's day and month come round next (today counts)."""
    this, nxt = _on_year(c, col, c.today.year), _on_year(c, col, c.today.year + 1)
    return case((this >= c.today, this), else_=nxt)


def _name(alias):
    return lambda c: alias.name


# ─────────────────────────────────────────────────────────────── JSON arrays, both databases

class _json_items(FunctionElement):
    """The elements of a JSON array column (nothing for NULL, a JSON null or a non-array), as rows."""
    name = "rb_json_items"
    inherit_cache = True


@compiles(_json_items)
def _json_items_sqlite(el, compiler, **kw):
    x = compiler.process(el.clauses, **kw)
    return f"json_each(CASE WHEN json_type({x}) = 'array' THEN {x} ELSE '[]' END)"


@compiles(_json_items, "postgresql")
def _json_items_pg(el, compiler, **kw):
    x = compiler.process(el.clauses, **kw)
    return (f"json_array_elements(CASE WHEN json_typeof(CAST({x} AS json)) = 'array' THEN CAST({x} AS json) "
            f"ELSE CAST('[]' AS json) END)")


class _jtext(FunctionElement):
    """A key of a JSON object, as text: _jtext(value, literal_column("'code'"))."""
    name = "rb_jtext"
    type = String()
    inherit_cache = True


class _jnum(FunctionElement):
    name = "rb_jnum"
    type = Float()
    inherit_cache = True


@compiles(_jtext)
@compiles(_jnum)
def _jget_sqlite(el, compiler, **kw):
    v, k = [compiler.process(x, **kw) for x in el.clauses]
    return f"json_extract({v}, '$.' || {k})"


@compiles(_jtext, "postgresql")
def _jtext_pg(el, compiler, **kw):
    v, k = [compiler.process(x, **kw) for x in el.clauses]
    return f"({v} ->> {k})"


@compiles(_jnum, "postgresql")
def _jnum_pg(el, compiler, **kw):
    v, k = [compiler.process(x, **kw) for x in el.clauses]
    return f"CAST({v} ->> {k} AS FLOAT)"


def _k(key: str):
    assert key.isidentifier()
    return literal_column(f"'{key}'")


def _s(text: str):
    return cast(literal(text), String)   # typed: PostgreSQL won't guess a UNION column from a bare parameter


# ─────────────────────────────────────────────────────────────── salary lines (one row per payslip line)

KINDS = ("earning", "arrears", "deduction", "employer", "reimbursement")
# (column, code, label, kind): the fixed amounts of a payroll record
FIXED_LINES = (
    ("basic_salary", "basic", "Basic", "earning"),
    ("hra", "hra", "HRA", "earning"),
    ("overtime_pay", "overtime", "Overtime pay", "earning"),
    ("bonus", "bonus", "Bonus", "earning"),
    ("employee_pf", "employee_pf", "Employee PF", "deduction"),
    ("esi", "esi", "ESI", "deduction"),
    ("tds", "tds", "TDS", "deduction"),
    ("professional_tax", "professional_tax", "Professional tax", "deduction"),
    ("lwf_employee", "lwf_employee", "LWF (employee)", "deduction"),
    ("loan_recovery", "loan_recovery", "Loan recovery", "deduction"),
    ("employer_pf", "employer_pf", "Employer PF", "employer"),
    ("employer_esi", "employer_esi", "Employer ESI", "employer"),
    ("lwf_employer", "lwf_employer", "LWF (employer)", "employer"),
    ("air_ticket_accrual", "air_ticket", "Air ticket accrual", "employer"),
)
# (column, kind, code key or None, fixed code, label key, amount key): the JSON item lists
ITEM_LINES = (
    ("earning_items", "earning", "code", None, "label", "amount"),
    ("allowance_items", "earning", "kind", None, "label", "amount"),
    ("input_items", "earning", "kind", None, "label", "amount"),
    ("production_items", "earning", "code", None, "name", "pay"),
    ("arrears_items", "arrears", None, "arrears", "label", "amount"),
    ("deduction_items", "deduction", "kind", None, "label", "amount"),
    ("social_items", "deduction", None, "social_employee", "label", "employee"),
    ("social_items", "employer", None, "social_employer", "label", "employer"),
    ("employer_items", "employer", "code", None, "label", "amount"),
    ("reimbursement_items", "reimbursement", None, "reimbursement", "label", "amount"),
)
# employer_items repeats these (a structure's employer lines): the fixed columns are the ones counted
_EMPLOYER_FIXED = ("employer_pf", "employer_esi", "lwf_employer")


def _salary_lines_selectable():
    P = PayrollRecord.__table__.c
    common = lambda slot: [(P.id * 100 + slot).label("id"), P.id.label("record_id"),  # noqa: E731
                           P.employee_id.label("employee_id"), P.year.label("year"), P.month.label("month"),
                           P.status.label("status"), func.coalesce(P.currency, "INR").label("currency"),
                           P.run_kind.label("run_kind"), literal(slot).label("slot")]
    parts = []
    for slot, (col, code, label, kind) in enumerate(FIXED_LINES):
        amt = P[col]
        parts.append(select(*common(slot), _s(code).label("code"), _s(label).label("label"),
                            _s(kind).label("kind"), cast(amt, Float).label("amount"))
                     .where(func.coalesce(amt, 0) != 0))
    for i, (col, kind, code_key, code_const, label_key, amount_key) in enumerate(ITEM_LINES):
        slot = len(FIXED_LINES) + i
        j = _json_items(P[col]).table_valued(column("value"), name=f"rb_j{i}", joins_implicitly=True)
        v = j.c.value
        code = _s(code_const) if code_const else func.coalesce(_jtext(v, _k(code_key)), "")
        amount = _jnum(v, _k(amount_key))
        stmt = (select(*common(slot), code.label("code"),
                       func.coalesce(_jtext(v, _k(label_key)), code).label("label"),
                       _s(kind).label("kind"), amount.label("amount"))
                .select_from(PayrollRecord.__table__, j)
                .where(func.coalesce(amount, 0) != 0))
        if col == "employer_items":
            stmt = stmt.where(_jtext(v, _k("code")).notin_(_EMPLOYER_FIXED))
        parts.append(stmt)
    return union_all(*parts).subquery("rb_salary_lines")


class SalaryLine:
    """A read-only view: one payslip line (mapped onto the union, so `SalaryLine.id` works like a model's)."""


_lines = _salary_lines_selectable()
registry().map_imperatively(SalaryLine, _lines, primary_key=[_lines.c.id])


# ─────────────────────────────────────────────────────────────── the datasets

def _overtime():
    O = OvertimeApproval
    g = "Overtime"
    worked = (select(func.max(func.coalesce(AttendanceLog.overtime_minutes, 0)) / 60.0)
              .where(AttendanceLog.employee_id == O.employee_id, AttendanceLog.date == O.date)
              .correlate(O).scalar_subquery())
    fields = _person_fields() + [
        Field("date", "Date", "date", lambda c: O.date, g),
        Field("hours", "Hours asked", "number", lambda c: O.hours, g),
        Field("status", "Status", "text", lambda c: O.status, g, options=("pending", "approved", "rejected")),
        Field("approved_hours", "Hours approved", "number",
              lambda c: case((O.status == "approved", O.hours), else_=0.0), g),
        Field("worked_ot_hours", "Overtime worked that day (hours)", "number", lambda c: _f(worked), g),
        Field("reason", "Reason", "text", lambda c: O.reason, g, groupable=False),
        Field("asked_by_person", "Asked by the person", "bool", lambda c: _b(O.requested_by == O.employee_id), g),
        Field("decided_by", "Decided by", "text", _name(_By), g),
        Field("decided_on", "Decided on", "date", lambda c: c.day(O.decided_at), g),
        Field("requested_on", "Asked on", "date", lambda c: c.day(O.created_at), g),
        Field("note", "Note", "text", lambda c: O.note, g, groupable=False),
    ]
    return Dataset("overtime", "Overtime approvals", "One row per overtime request or approval (before it is "
                   "worked).", O, lambda c: O.employee_id, fields,
                   ["employee_name", "date", "hours", "status", "worked_ot_hours", "decided_by"],
                   [{"field": "date", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   joins=lambda c, stmt: stmt.outerjoin(_By, _By.id == O.decided_by))


def _timesheets():
    T = TimesheetSignoff
    g = "Sign-off"
    fields = _person_fields() + [
        Field("pay_month", "Month", "date", lambda c: c.month_start(T.year, T.month), g),
        Field("year", "Year", "number", lambda c: T.year, g, groupable=True, decimals=0),
        Field("month", "Month number", "number", lambda c: T.month, g, groupable=True, decimals=0),
        Field("signed_by", "Signed by", "text", _name(_By), g),
        Field("signed_on", "Signed on", "date", lambda c: c.day(T.signed_at), g),
        Field("note", "Note", "text", lambda c: T.note, g, groupable=False),
    ]
    return Dataset("timesheets", "Timesheet sign-offs", "One row per person per signed-off month.", T,
                   lambda c: T.employee_id, fields,
                   ["employee_name", "pay_month", "signed_by", "signed_on"],
                   [{"field": "pay_month", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   joins=lambda c, stmt: stmt.outerjoin(_By, _By.id == T.signed_by),
                   note="The HRMS keeps attendance by day, not project / task time entries: this is the monthly "
                        "sign-off; the days are in Attendance and the change requests in Attendance corrections.")


def _corrections():
    A = AttendanceCorrection
    g = "Correction"
    fields = _person_fields() + [
        Field("date", "Day", "date", lambda c: A.date, g),
        Field("status", "Status", "text", lambda c: A.status, g, options=CORRECTION_STATUSES),
        Field("check_in", "Check-in asked", "text", lambda c: _hhmm(c, A.login_time), g, groupable=False),
        Field("lunch", "Lunch asked", "text", lambda c: _hhmm(c, A.lunch_time), g, groupable=False),
        Field("check_out", "Check-out asked", "text", lambda c: _hhmm(c, A.logout_time), g, groupable=False),
        Field("reason", "Reason", "text", lambda c: A.reason, g, groupable=False),
        Field("asked_on", "Asked on", "date", lambda c: c.day(A.created_at), g),
        Field("decided_by", "Decided by", "text", _name(_By), g),
        Field("decided_on", "Decided on", "date", lambda c: c.day(A.decided_at), g),
        Field("days_to_decide", "Days to decide", "number",
              lambda c: c.hours_between(A.created_at, A.decided_at) / 24.0, g, decimals=1),
        Field("decision_note", "Decision note", "text", lambda c: A.decision_note, g, groupable=False),
    ]
    return Dataset("attendance_corrections", "Attendance corrections", "One row per request to change a day's "
                   "times (regularisation).", A, lambda c: A.employee_id, fields,
                   ["employee_name", "date", "check_in", "check_out", "status", "decided_by"],
                   [{"field": "date", "dir": "desc"}],
                   joins=lambda c, stmt: stmt.outerjoin(_By, _By.id == A.decided_by))


def _field_visits():
    V, PL = FieldVisit, FieldPlace
    g = "Visit"
    fields = _person_fields() + [
        Field("day", "Day", "date", lambda c: V.day, g),
        Field("place", "Place", "text", lambda c: V.place_name, g),
        Field("address", "Address", "text", lambda c: PL.address, g, groupable=False),
        Field("saved_place", "A saved place", "bool", lambda c: _b(V.place_id.isnot(None)), g),
        Field("place_source", "Place added by", "text", lambda c: PL.source, g, options=("hr", "spot")),
        Field("status", "Status", "text", lambda c: V.status, g, options=("open", "done", "not_ended")),
        Field("minutes", "Minutes at the place", "number",
              lambda c: c.hours_between(V.started_at, V.ended_at) * 60.0, g, decimals=0),
        Field("hours", "Hours at the place", "number", lambda c: c.hours_between(V.started_at, V.ended_at), g),
        Field("distance_m", "Metres from the place at the start", "number", lambda c: V.distance_m, g, decimals=0),
        Field("outside_radius", "Started outside the place's radius", "bool",
              lambda c: _b(and_(V.distance_m.isnot(None), PL.radius_m.isnot(None), V.distance_m > PL.radius_m)), g),
        Field("photo", "Photo", "bool", lambda c: _b(V.photo_stored.isnot(None)), g),
        Field("note", "Note", "text", lambda c: V.note, g, groupable=False),
    ]
    return Dataset("field_visits", "Field visits", "One row per visit to a customer place or site.", V,
                   lambda c: V.employee_id, fields,
                   ["employee_name", "day", "place", "status", "hours", "distance_m"],
                   [{"field": "day", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   joins=lambda c, stmt: stmt.outerjoin(PL, PL.id == V.place_id),
                   note="Kilometres per day are in the Field days dataset.")


def _field_days():
    D = FieldDay
    g = "Day"
    fields = _person_fields() + [
        Field("day", "Day", "date", lambda c: D.day, g),
        Field("km", "Km", "number", lambda c: D.km, g),
        Field("points", "Location points", "number", lambda c: D.points, g, decimals=0),
        Field("first_time", "First location", "time", lambda c: D.first_at, g),
        Field("last_time", "Last location", "time", lambda c: D.last_at, g),
        Field("no_location_min", "Minutes with no location on duty", "number", lambda c: D.no_location_min, g,
              decimals=0),
        Field("visits", "Visits", "number", lambda c: D.visits, g, decimals=0),
        Field("alerts", "Alerts", "number", lambda c: D.alerts, g, decimals=0),
        Field("mock_points", "Fake-location points", "number", lambda c: D.mock_points, g, decimals=0),
    ]
    return Dataset("field_days", "Field days (km)", "One row per field person per day with a location: km, "
                   "time with no location on duty, visits and alerts (35 C). First / last times are UTC.", D,
                   lambda c: D.employee_id, fields, ["employee_name", "day", "km", "no_location_min", "visits"],
                   [{"field": "day", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}])


def _field_alerts():
    A = FieldAlert
    g = "Alert"
    fields = _person_fields() + [
        Field("day", "Day", "date", lambda c: c.day(A.at), g),
        Field("kind", "Alert", "text", lambda c: A.kind, g,
              options=("arrived", "left", "out_of_area", "no_location", "long_stop", "mock", "stopped")),
        Field("place", "Place", "text", lambda c: A.place_name, g),
        Field("minutes", "Minutes", "number", lambda c: A.minutes, g, decimals=0),
        Field("ended", "Ended", "bool", lambda c: _b(A.ended_at.isnot(None)), g),
        Field("seen", "Seen by the manager", "bool", lambda c: _b(A.seen_at.isnot(None)), g),
    ]
    return Dataset("field_alerts", "Field alerts", "One row per GPS alert (35 C). The day is UTC.", A,
                   lambda c: A.employee_id, fields, ["employee_name", "day", "kind", "place", "minutes"],
                   [{"field": "day", "dir": "desc"}])


def _hiring():
    A, P, V = rec_m.Application, rec_m.Applicant, rec_m.Vacancy
    g = "Application"
    days_in_stage = lambda c: _days_since(c, A.stage_at)  # noqa: E731
    fields = _person_fields("Hiring manager") + [
        Field("applicant", "Applicant", "text", lambda c: P.name, g),
        Field("applicant_phone", "Applicant's phone", "text", lambda c: P.phone, g, sensitive="phone",
              groupable=False, filterable=False),
        Field("applicant_email", "Applicant's e-mail", "text", lambda c: P.email, g, groupable=False),
        Field("city", "City", "text", lambda c: P.city, g),
        Field("experience_years", "Years of experience", "number", lambda c: P.experience_years, g, decimals=1),
        Field("current_employer", "Current employer", "text", lambda c: P.current_employer, g),
        Field("expected_pay", "Expected pay", "number", lambda c: func.coalesce(A.expected_pay, P.expected_pay), g,
              sensitive=PAY),
        Field("notice_days", "Notice (days)", "number", lambda c: P.notice_days, g, groupable=True, decimals=0),
        Field("source", "Source", "text", lambda c: A.source, g, options=rec_m.CHANNELS),
        Field("vacancy", "Vacancy", "text", lambda c: V.title, g),
        Field("vacancy_code", "Vacancy code", "text", lambda c: V.code, g),
        Field("vacancy_designation", "Job", "text", lambda c: V.designation, g),
        Field("vacancy_status", "Vacancy status", "text", lambda c: V.status, g, options=rec_m.VACANCY_STATUSES),
        Field("vacancy_site", "Vacancy's site", "text", lambda c: _Site.name, g, dynamic="site"),
        Field("recruiter", "Recruiter", "text", _name(_By), g),
        Field("stage", "Stage", "text", lambda c: A.stage, g, options=rec_m.STAGES),
        Field("open", "Still open", "bool", lambda c: _b(A.stage.in_(rec_m.OPEN_STAGES)), g),
        Field("screening", "Screening", "text", lambda c: A.screening, g,
              options=("pending", "asking", "passed", "failed", "needs_hr")),
        Field("score", "Match score", "number", lambda c: A.score, g, decimals=0),
        Field("applied_on", "Applied on", "date", lambda c: c.day(A.applied_at), g),
        Field("stage_on", "In this stage since", "date", lambda c: c.day(A.stage_at), g),
        Field("days_in_stage", "Days in this stage", "number", days_in_stage, g, decimals=0),
        Field("selected", "Selected (a candidate)", "bool", lambda c: _b(A.candidate_id.isnot(None)), g),
        Field("outcome_reason", "Why rejected / withdrawn", "text", lambda c: A.outcome_reason, g, groupable=False),
    ]

    def joins(c, stmt):
        return (stmt.join(P, P.id == A.applicant_id).join(V, V.id == A.vacancy_id)
                .outerjoin(_Site, _Site.id == V.location_id).outerjoin(_By, _By.id == V.recruiter_id))

    # the person join comes before `joins`: the hiring manager through a subquery
    Vx = aliased(V, name="rbx_vacancy")
    manager = select(Vx.hiring_manager_id).where(Vx.id == A.vacancy_id).correlate(A).scalar_subquery()
    return Dataset("hiring", "Job applications", "One row per application (an applicant for a vacancy).", A,
                   lambda c: manager, fields,
                   ["applicant", "vacancy", "stage", "source", "score", "applied_on"],
                   [{"field": "applied_on", "dir": "desc"}], outer=True, joins=joins,
                   unowned=lambda c, locs: V.location_id.in_(locs), hr_only=True,
                   note="Applicants are not employees: the person columns are the vacancy's hiring manager's (blank "
                        "when none). An HR limited to some companies sees the applications for vacancies at their "
                        "sites.")


def _candidates():
    C = Candidate
    g = "Candidate"
    last_offer = (select(Offer.status).where(Offer.candidate_id == C.id).order_by(Offer.id.desc()).limit(1)
                  .correlate(C).scalar_subquery())
    fields = _person_fields("Reporting manager") + [
        Field("candidate", "Candidate", "text", lambda c: C.name, g),
        Field("candidate_phone", "Candidate's phone", "text", lambda c: C.phone, g, sensitive="phone",
              groupable=False, filterable=False),
        Field("job", "Job", "text", lambda c: C.designation, g),
        Field("joining_department", "Joining department", "text", lambda c: C.department, g),
        Field("joining_site", "Joining site", "text", lambda c: _Site.name, g, dynamic="site"),
        Field("joining_date", "Joining date", "date", lambda c: C.joining_date, g),
        Field("status", "Status", "text", lambda c: C.status, g, options=CANDIDATE_STATUSES),
        Field("on_the_way", "Still on the way in", "bool", lambda c: _b(C.status.in_(CANDIDATE_OPEN)), g),
        Field("source", "Source", "text", lambda c: C.source, g, options=CANDIDATE_SOURCES),
        Field("joining_type", "Employment type", "text", lambda c: C.employment_type, g, options=EMPLOYEE_EMPLOYMENT),
        Field("offered_salary", "Monthly salary offered", "number", lambda c: C.monthly_salary, g, sensitive=PAY),
        Field("ctc_annual", "CTC a year", "number", lambda c: C.ctc_annual, g, sensitive=PAY),
        Field("offer_status", "Latest offer", "text", lambda c: last_offer, g, options=OFFER_STATUSES),
        Field("drop_reason", "Why dropped", "text", lambda c: C.drop_reason, g, groupable=False),
        Field("selected_on", "Selected on", "date", lambda c: c.day(C.created_at), g),
        Field("hired", "Hired", "bool", lambda c: _b(C.employee_id.isnot(None)), g),
    ]
    return Dataset("candidates", "Selected candidates and offers", "One row per selected candidate, from the offer "
                   "to Day 1.", C, lambda c: C.reporting_manager_id, fields,
                   ["candidate", "job", "joining_site", "joining_date", "status", "offer_status"],
                   [{"field": "joining_date", "dir": "desc"}], outer=True,
                   joins=lambda c, stmt: stmt.outerjoin(_Site, _Site.id == C.location_id),
                   unowned=lambda c, locs: C.location_id.in_(locs), hr_only=True,
                   note="The person columns are the reporting manager's (blank when none); an HR limited to some "
                        "companies sees the candidates joining at their sites.")


def _requisitions():
    R = rec_m.Requisition
    g = "Requisition"
    fields = _person_fields("Raised by") + [
        Field("number", "Requisition", "text", lambda c: R.number, g, groupable=False),
        Field("job", "Job", "text", lambda c: R.designation, g),
        Field("for_department", "For department", "text", lambda c: Department.name, g),
        Field("for_site", "For site", "text", lambda c: _Site.name, g, dynamic="site"),
        Field("headcount", "Headcount", "number", lambda c: R.headcount, g, decimals=0),
        Field("status", "Status", "text", lambda c: R.status, g, options=rec_m.REQ_STATUSES),
        Field("reason", "Reason", "text", lambda c: R.reason, g, options=("new", "replacement", "seasonal")),
        Field("employment_type_needed", "Employment type", "text", lambda c: R.employment_type, g,
              options=EMPLOYEE_EMPLOYMENT),
        Field("budget_monthly", "Budget a head (monthly)", "number", lambda c: R.budget_monthly, g, sensitive=PAY),
        Field("over_plan_by", "Over the headcount plan by", "number", lambda c: R.over_plan_by, g, decimals=0),
        Field("needed_by", "Needed by", "date", lambda c: R.needed_by, g),
        Field("late", "Past the needed-by date", "bool",
              lambda c: _b(and_(R.needed_by < c.today, R.status.in_(("pending", "approved")))), g),
        Field("raised_on", "Raised on", "date", lambda c: c.day(R.created_at), g),
        Field("decided_on", "Decided on", "date", lambda c: c.day(R.decided_at), g),
    ]

    def joins(c, stmt):
        return (stmt.outerjoin(_Site, _Site.id == R.location_id)
                .outerjoin(Department, Department.id == R.department_id))

    return Dataset("requisitions", "Hiring requisitions", "One row per request for headcount.", R,
                   lambda c: R.raised_by, fields,
                   ["number", "job", "for_site", "headcount", "status", "needed_by"],
                   [{"field": "raised_on", "dir": "desc"}], outer=True, joins=joins,
                   unowned=lambda c, locs: R.location_id.in_(locs), hr_only=True)


def _exits():
    X, S = exit_m.ExitCase, FinalSettlement
    g, f = "Exit", "Full & final"
    fields = _person_fields() + [
        Field("kind", "Kind", "text", lambda c: X.kind, g, options=exit_m.KINDS),
        Field("started_by", "Started by", "text", lambda c: X.started_by, g, options=("employee", "hr")),
        Field("reason", "Reason", "text", lambda c: X.reason_code, g, options=exit_m.REASONS),
        Field("status", "Status", "text", lambda c: X.status, g, options=exit_m.STATUSES),
        Field("open", "Still open", "bool", lambda c: _b(X.status.in_(exit_m.OPEN)), g),
        Field("asked_on", "Asked / started on", "date", lambda c: c.day(X.created_at), g),
        Field("notice_days", "Notice (days)", "number", lambda c: X.notice_days, g, groupable=True, decimals=0),
        Field("requested_last_day", "Last day asked", "date", lambda c: X.requested_last_day, g),
        Field("earliest_last_day", "Notice ends", "date", lambda c: X.earliest_last_day, g),
        Field("last_day", "Last day (agreed)", "date", lambda c: X.last_day, g),
        Field("shortfall_days", "Notice short by (days)", "number", lambda c: X.shortfall_days, g, decimals=0),
        Field("shortfall", "Short notice", "text", lambda c: X.shortfall, g, options=("none", "waived", "recovered")),
        Field("manager_acknowledged", "Manager acknowledged", "bool", lambda c: _b(X.manager_at.isnot(None)), g),
        Field("hr_decided_on", "HR decided on", "date", lambda c: c.day(X.hr_at), g),
        Field("interviewed", "Exit interview done", "bool", lambda c: _b(X.interview.isnot(None)), g),
        Field("access_off", "Access ended", "bool", lambda c: _b(X.access_off_at.isnot(None)), g),
        Field("ff_status", "F&F status", "text", lambda c: S.status, f, options=("draft", "approved")),
        Field("ff_amount", "F&F amount", "number", lambda c: S.total, f, sensitive=PAY),
        Field("ff_currency", "F&F currency", "text", lambda c: S.currency, f),
        Field("ff_approved_on", "F&F approved on", "date", lambda c: c.day(S.approved_at), f),
        Field("ff_done", "F&F settled", "bool", lambda c: _b(S.status == "approved"), f),
    ]
    return Dataset("exits", "Exits and full & final", "One row per exit (resignation or HR-started), with its "
                   "full & final settlement.", X, lambda c: X.employee_id, fields,
                   ["employee_name", "kind", "status", "asked_on", "last_day", "ff_status"],
                   [{"field": "asked_on", "dir": "desc"}],
                   joins=lambda c, stmt: stmt.outerjoin(S, S.id == X.settlement_id)       # 69: not a confidential one
                   .where(or_(X.confidential == false(), X.released_at.isnot(None)))
                   .where(X.id.notin_(_restricted_exits(c) or {0})))


def _restricted_exits(c) -> set[int]:
    """§78 C: exits restricted to named HR people that this report's viewer is left out of."""
    from app.services import case_access
    return case_access.hidden_ids(c.db, "exit", getattr(c, "viewer", None))


def _learning():
    A, C = learn_m.CourseAssignment, learn_m.Course
    g = "Course"
    fields = _person_fields() + [
        Field("course", "Course", "text", lambda c: C.title, g),
        Field("category", "Category", "text", lambda c: C.category, g, options=learn_m.CATEGORIES),
        Field("required_before_work", "Needed before work", "bool", lambda c: C.required_before_work, g),
        Field("source", "Assigned by", "text", lambda c: A.source, g, options=learn_m.SOURCES),
        Field("status", "Status", "text", lambda c: A.status, g, options=learn_m.STATUSES),
        Field("open", "Not done yet", "bool", lambda c: _b(A.status.in_(learn_m.OPEN)), g),
        Field("completed", "Passed", "bool", lambda c: _b(A.status == "passed"), g),
        Field("due_on", "Due", "date", lambda c: A.due_on, g),
        Field("overdue", "Overdue", "bool",
              lambda c: _b(and_(A.due_on < c.today, A.status.in_(learn_m.OPEN))), g),
        Field("score", "Score %", "number", lambda c: A.score, g, decimals=0),
        Field("attempts", "Attempts", "number", lambda c: A.attempts, g, groupable=True, decimals=0),
        Field("assigned_on", "Assigned on", "date", lambda c: c.day(A.created_at), g),
        Field("completed_on", "Completed on", "date", lambda c: c.day(A.completed_at), g),
        Field("completed_via", "Completed by", "text", lambda c: A.completed_via, g, options=learn_m.VIA),  # §75
        Field("valid_until", "Valid until", "date", lambda c: A.valid_until, g),
        Field("lapsed", "Pass lapsed", "bool", lambda c: _b(and_(A.valid_until.isnot(None), A.valid_until < c.today)),
              g),
        Field("certificate", "Certificate", "text", lambda c: A.certificate_no, g, groupable=False),
        Field("est_minutes", "Course length (minutes)", "number", lambda c: C.est_minutes, g, decimals=0),
    ]
    return Dataset("learning", "Course assignments", "One row per course given to a person (assigned to passed).",
                   A, lambda c: A.employee_id, fields,
                   ["employee_name", "course", "status", "due_on", "score", "completed_on"],
                   [{"field": "due_on", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   joins=lambda c, stmt: stmt.join(C, C.id == A.course_id))


def _gate():
    G = gate_m.GatePass
    g = "Gate pass"
    fields = _person_fields() + [
        Field("day", "Day", "date", lambda c: G.day, g),
        Field("kind", "Kind", "text", lambda c: G.kind, g, options=gate_m.GATE_KINDS),
        Field("status", "Status", "text", lambda c: G.status, g, options=gate_m.GATE_STATUSES),
        Field("reason", "Reason", "text", lambda c: G.reason, g, groupable=False),
        Field("planned_out", "Out (planned)", "text", lambda c: _hhmm(c, G.out_time), g, groupable=False),
        Field("planned_back", "Back (planned)", "text", lambda c: _hhmm(c, G.back_time), g, groupable=False),
        Field("went_out", "Went out", "bool", lambda c: _b(G.out_at.isnot(None)), g),
        Field("minutes_out", "Minutes out", "number", lambda c: G.minutes, g, decimals=0),
        Field("over_allowance", "Over the short-leave allowance", "bool", lambda c: G.over_allowance, g),
        Field("not_back", "Not back", "bool", lambda c: _b(G.status == "not_back"), g),
        Field("approver", "Approver", "text", _name(_By), g),
        Field("gate_site", "Gate's site", "text", lambda c: _Site.name, g, dynamic="site"),
        Field("source", "Asked by", "text", lambda c: G.source, g, options=("app", "whatsapp")),
    ]

    def joins(c, stmt):
        return stmt.outerjoin(_Site, _Site.id == G.location_id).outerjoin(_By, _By.id == G.approver_id)

    return Dataset("gate", "Gate passes", "One row per gate pass (a person going out during the shift).", G,
                   lambda c: G.employee_id, fields,
                   ["employee_name", "day", "kind", "status", "minutes_out", "approver"],
                   [{"field": "day", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}], joins=joins)


def _visitors():
    V = gate_m.Visitor
    g = "Visitor"
    fields = _person_fields("Host") + [
        Field("visitor", "Visitor", "text", lambda c: V.name, g),
        Field("visitor_phone", "Visitor's phone", "text", lambda c: V.phone, g, sensitive="phone", groupable=False,
              filterable=False),
        Field("company", "Company", "text", lambda c: V.company, g),
        Field("purpose", "Purpose", "text", lambda c: V.purpose, g, groupable=False),
        Field("people", "People", "number", lambda c: V.people, g, decimals=0),
        Field("status", "Status", "text", lambda c: V.status, g, options=gate_m.VISITOR_STATUSES),
        Field("visit_date", "Date", "date", lambda c: c.day(func.coalesce(V.in_at, V.created_at)), g),
        Field("expected_on", "Expected on", "date", lambda c: V.expected_on, g),
        Field("invited", "Invited by the host", "bool", lambda c: _b(V.expected_on.isnot(None)), g),
        Field("came_in", "Came in", "bool", lambda c: _b(V.in_at.isnot(None)), g),
        Field("minutes_inside", "Minutes inside", "number", lambda c: c.hours_between(V.in_at, V.out_at) * 60.0, g,
              decimals=0),
        Field("safety_ok", "Safety briefing done", "bool", lambda c: V.safety_ok, g),
        Field("vehicle", "Vehicle", "text", lambda c: V.vehicle, g, groupable=False),
        Field("visit_site", "Site", "text", lambda c: _Site.name, g, dynamic="site"),
    ]
    return Dataset("visitors", "Visitors", "One row per visitor at the gate.", V, lambda c: V.host_id, fields,
                   ["visitor", "company", "visit_date", "status", "employee_name", "visit_site"],
                   [{"field": "visit_date", "dir": "desc"}], outer=True,
                   joins=lambda c, stmt: stmt.outerjoin(_Site, _Site.id == V.location_id),
                   unowned=lambda c, locs: V.location_id.in_(locs),
                   note="The person columns are the host's (blank when none); an HR limited to some companies sees "
                        "the visitors at their sites.")


def _material():
    M = gate_m.MaterialPass
    g = "Material pass"
    items = (select(func.count(gate_m.MaterialItem.id)).where(gate_m.MaterialItem.pass_id == M.id)
             .correlate(M).scalar_subquery())
    open_ = ("out", "part_back")
    fields = _person_fields("Asked by") + [
        Field("number", "Pass", "text", lambda c: M.number, g, groupable=False),
        Field("kind", "Kind", "text", lambda c: M.kind, g, options=gate_m.MATERIAL_KINDS),
        Field("purpose", "Purpose", "text", lambda c: M.purpose, g, groupable=False),
        Field("party", "Sent to", "text", lambda c: M.party, g),
        Field("status", "Status", "text", lambda c: M.status, g, options=gate_m.MATERIAL_STATUSES),
        Field("items", "Items", "number", lambda c: items, g, decimals=0),
        Field("expected_back", "Due back", "date", lambda c: M.expected_back, g),
        Field("overdue", "Overdue back", "bool",
              lambda c: _b(and_(M.kind == "returnable", M.status.in_(open_), M.expected_back < c.today)), g),
        Field("out_on", "Went out on", "date", lambda c: c.day(M.out_at), g),
        Field("closed_on", "Closed on", "date", lambda c: c.day(M.closed_at), g),
        Field("approver", "Approver", "text", _name(_By), g),
        Field("pass_site", "Site", "text", lambda c: _Site.name, g, dynamic="site"),
        Field("raised_on", "Raised on", "date", lambda c: c.day(M.created_at), g),
    ]

    def joins(c, stmt):
        return stmt.outerjoin(_Site, _Site.id == M.location_id).outerjoin(_By, _By.id == M.approver_id)

    return Dataset("material_passes", "Material gate passes", "One row per material pass (goods going out).", M,
                   lambda c: M.requested_by, fields,
                   ["number", "kind", "party", "status", "expected_back", "pass_site"],
                   [{"field": "raised_on", "dir": "desc"}], outer=True, joins=joins,
                   unowned=lambda c, locs: M.location_id.in_(locs))


def _leave_balances():
    """43 A: one row per person, leave type and year (a balance made when first used, at year end or on import)."""
    B, R = LeaveBalance, LeaveRequest
    g = "Balance"

    def pending(c):
        return (select(func.coalesce(func.sum(R.days_requested - func.coalesce(R.lop_days, 0)), 0.0))
                .where(R.employee_id == B.employee_id, R.leave_type == B.leave_type,
                       R.status.in_(("pending", "pending_hr")), R.start_date >= c.month_start(B.year, 1),
                       R.start_date < c.month_start(B.year + 1, 1))
                .correlate(B).scalar_subquery())

    def left(c):
        return func.coalesce(B.total_days, 0) - func.coalesce(B.used_days, 0)

    fields = _person_fields() + [
        Field("leave_type", "Leave type", "text", lambda c: B.leave_type, g, dynamic="leave_type"),
        Field("year", "Year", "number", lambda c: B.year, g, groupable=True, decimals=0),
        Field("this_year", "This year", "bool", lambda c: _b(B.year == c.today.year), g),
        Field("entitled", "Entitled (with carried)", "number", lambda c: _f(B.total_days), g, decimals=1),
        Field("carried", "Carried from last year", "number", lambda c: _f(func.coalesce(B.carried_days, 0)), g,
              decimals=1),
        Field("used", "Used", "number", lambda c: _f(func.coalesce(B.used_days, 0)), g, decimals=1),
        Field("lop", "Unpaid (LOP) days", "number", lambda c: _f(func.coalesce(B.lop_days, 0)), g, decimals=1),
        Field("left", "Left (entitled - used)", "number", lambda c: _f(left(c)), g, decimals=1),
        Field("pending", "Waiting for approval", "number", lambda c: _f(pending(c)), g, decimals=1),
        Field("available", "Available (left - waiting)", "number",
              lambda c: _f(case((left(c) - pending(c) > 0, left(c) - pending(c)), else_=0.0)), g, decimals=1),
    ]
    return Dataset("leave_balances", "Leave balances", "One row per person, leave type and year: entitled, used, "
                   "waiting and available days.", B, lambda c: B.employee_id, fields,
                   ["employee_name", "leave_type", "year", "entitled", "used", "pending", "available"],
                   [{"field": "employee_name", "dir": "asc"}, {"field": "leave_type", "dir": "asc"}])


def _team_metrics():
    """43 D: one row per team, month and measure (the nightly job's figures; past months stay as they were)."""
    from app.models.leaderboard import TeamMetricSnapshot as T
    from app.services.team_efficiency import KIND_LABEL, MEASURES
    g = "Team"
    measure = case(*[(T.measure == k, m[0]) for k, m in MEASURES.items()], else_=T.measure)
    kind = case(*[(T.kind == k, v) for k, v in KIND_LABEL.items()], else_=T.kind)
    unit = case(*[(T.measure == k, m[1]) for k, m in MEASURES.items() if m[1]], else_="")
    fields = _person_fields() + [
        Field("team_kind", "Team is a", "text", lambda c: kind, g, options=tuple(KIND_LABEL.values())),
        Field("team", "Team", "text", lambda c: T.name, g),
        Field("month", "Month", "date", lambda c: T.month, g),
        Field("measure", "Measure", "text", lambda c: measure, g, options=tuple(m[0] for m in MEASURES.values())),
        Field("unit", "Unit", "text", lambda c: unit, g),
        Field("value", "Value", "number", lambda c: _f(T.value), g, decimals=1),
        Field("target", "Target", "number", lambda c: _f(T.target), g, decimals=1),
        Field("below", "Worse than the target", "bool", lambda c: _b(T.below), g),
        Field("people", "People", "number", lambda c: T.people, g, decimals=0),
    ]
    return Dataset("team_metrics", "Team metrics (monthly)", "One row per team, month and measure: attendance, time, "
                   "output, goals, work, people and safety.", T, lambda c: cast(literal(None), Integer), fields,
                   ["team_kind", "team", "month", "measure", "value", "target"],
                   [{"field": "month", "dir": "desc"}, {"field": "team", "dir": "asc"}], outer=True, hr_only=True,
                   unowned=lambda c, locs: or_(T.kind != "site", case((T.kind == "site", T.key), else_=None)
                                               .in_([str(i) for i in locs])),
                   note="Teams are not people: the person columns are blank. Worked out every night.")


def _loans():
    L = EmployeeLoan
    g = "Loan"
    recovered = (select(func.coalesce(func.sum(LoanRecovery.amount), 0.0)).where(LoanRecovery.loan_id == L.id)
                 .correlate(L).scalar_subquery())
    balance = lambda c: case((L.status == "active", L.amount - recovered), else_=0.0)  # noqa: E731
    fields = _person_fields() + [
        Field("kind", "Kind", "text", lambda c: L.kind, g, options=LOAN_KINDS),
        Field("status", "Status", "text", lambda c: L.status, g, options=("active", "closed", "cancelled")),
        Field("amount", "Amount", "number", lambda c: L.amount, g, sensitive=PAY),
        Field("instalment", "Monthly instalment (EMI)", "number", lambda c: L.instalment, g, sensitive=PAY),
        Field("recovered", "Recovered so far", "number", lambda c: _f(recovered), g, sensitive=PAY),
        Field("balance", "Balance", "number", lambda c: _f(balance(c)), g, sensitive=PAY),
        Field("instalments_left", "Instalments left", "number",
              lambda c: case((L.instalment > 0, balance(c) / L.instalment), else_=None), g, sensitive=PAY,
              decimals=1),
        Field("starts", "Recovery starts", "date", lambda c: c.month_start(L.start_year, L.start_month), g),
        Field("reason", "Reason", "text", lambda c: L.reason, g, groupable=False),
        Field("given_on", "Given on", "date", lambda c: c.day(L.created_at), g),
    ]
    return Dataset("loans", "Loans and advances", "One row per loan or salary advance being recovered from pay.", L,
                   lambda c: L.employee_id, fields,
                   ["employee_name", "kind", "amount", "instalment", "balance", "status"],
                   [{"field": "given_on", "dir": "desc"}], area="pay", hr_only=True)


def _advances():
    A = SalaryAdvance
    g = "Advance"
    fields = _person_fields() + [
        Field("pay_month", "Month", "date", lambda c: c.month_start(A.year, A.month), g),
        Field("amount", "Asked", "number", lambda c: A.amount, g, sensitive=PAY),
        Field("approved_amount", "Approved", "number", lambda c: A.approved_amount, g, sensitive=PAY),
        Field("currency", "Currency", "text", lambda c: A.currency, g),
        Field("status", "Status", "text", lambda c: A.status, g, options=ADVANCE_STATUSES),
        Field("reason", "Reason", "text", lambda c: A.reason, g, groupable=False),
        Field("asked_on", "Asked on", "date", lambda c: c.day(A.created_at), g),
        Field("decided_on", "Decided on", "date", lambda c: c.day(A.decided_at), g),
        Field("paid_on", "Paid on", "date", lambda c: c.day(A.paid_at), g),
    ]
    return Dataset("salary_advances", "Salary advance requests", "One row per salary advance asked from the pay "
                   "earned so far.", A, lambda c: A.employee_id, fields,
                   ["employee_name", "pay_month", "amount", "approved_amount", "status", "paid_on"],
                   [{"field": "asked_on", "dir": "desc"}], area="pay", hr_only=True)


def _salary_lines():
    S = SalaryLine
    g = "Line"
    fields = _person_fields() + [
        Field("pay_month", "Month", "date", lambda c: c.month_start(S.year, S.month), g),
        Field("year", "Year", "number", lambda c: S.year, g, groupable=True, decimals=0),
        Field("month", "Month number", "number", lambda c: S.month, g, groupable=True, decimals=0),
        Field("component_code", "Component code", "text", lambda c: S.code, g),
        Field("component", "Component", "text", lambda c: S.label, g),
        Field("kind", "Kind", "text", lambda c: S.kind, g, options=KINDS),
        Field("amount", "Amount", "number", lambda c: S.amount, g, sensitive=PAY),
        Field("currency", "Currency", "text", lambda c: S.currency, g),
        Field("status", "Status", "text", lambda c: S.status, g, options=("draft", "final")),
        Field("run", "Run", "text", lambda c: S.run_kind, g, options=("regular", "off_cycle")),
    ]
    return Dataset("salary_lines", "Salary components (one row per payslip line)", "One row per earning, "
                   "deduction, employer contribution, arrears or reimbursement line of each payslip.", S,
                   lambda c: S.employee_id, fields,
                   ["employee_name", "pay_month", "kind", "component", "amount", "currency"],
                   [{"field": "pay_month", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   area="pay", hr_only=True,
                   note="Earnings and arrears add up to gross pay; net pay is gross less the deductions plus the "
                        "reimbursements. Employer lines are the company's cost on top. Group by currency before "
                        "adding up across entities.")


def _statutory():
    P, ST = PayrollRecord, EmployeeStatutory
    g, ids = "Statutory", "Numbers"

    def amount(key, label, col):
        return Field(key, label, "number", lambda c: func.coalesce(col, 0.0), g, sensitive=PAY)

    esi_wages = lambda c: case((func.coalesce(P.esi, 0) > 0, func.coalesce(P.esi_wages, P.gross_salary)),  # noqa: E731
                               else_=0.0)
    emp_total = (func.coalesce(P.employee_pf, 0) + func.coalesce(P.esi, 0) + func.coalesce(P.professional_tax, 0)
                 + func.coalesce(P.lwf_employee, 0) + func.coalesce(P.tds, 0) + func.coalesce(P.social_employee, 0))
    er_total = (func.coalesce(P.employer_pf, 0) + func.coalesce(P.employer_esi, 0) + func.coalesce(P.lwf_employer, 0)
                + func.coalesce(P.social_employer, 0))
    fields = _person_fields() + [
        Field("pay_month", "Month", "date", lambda c: c.month_start(P.year, P.month), "Payroll"),
        Field("year", "Year", "number", lambda c: P.year, "Payroll", groupable=True, decimals=0),
        Field("month", "Month number", "number", lambda c: P.month, "Payroll", groupable=True, decimals=0),
        Field("status", "Status", "text", lambda c: P.status, "Payroll", options=("draft", "final")),
        Field("currency", "Currency", "text", lambda c: func.coalesce(P.currency, "INR"), "Payroll"),
        Field("contractor", "Contractor statement", "bool", lambda c: _b(func.coalesce(P.is_contractor, False)),
              "Payroll"),
        Field("uan", "UAN", "text", lambda c: ST.uan, ids, sensitive="uan", groupable=False, filterable=False),
        Field("esic_ip", "ESIC IP number", "text", lambda c: ST.esic_ip, ids, sensitive="esic_ip", groupable=False,
              filterable=False),
        Field("pan", "PAN", "text", lambda c: ST.pan, ids, sensitive="pan", groupable=False, filterable=False),
        Field("has_uan", "Has a UAN", "bool", lambda c: _b(and_(ST.uan.isnot(None), ST.uan != "")), ids),
        Field("has_esic_ip", "Has an ESIC IP number", "bool", lambda c: _b(and_(ST.esic_ip.isnot(None), ST.esic_ip != "")),
              ids),
        amount("gross", "Gross pay", P.gross_salary),
        Field("pf_wages", "PF wages", "number",            # older records: the basic when PF was taken
              lambda c: func.coalesce(P.pf_wages, case((P.employee_pf > 0, P.basic_salary), else_=0.0), 0.0), g,
              sensitive=PAY),
        amount("employee_pf", "Employee PF", P.employee_pf),
        amount("employer_pf", "Employer PF", P.employer_pf),
        Field("esi_wages", "ESI wages", "number", esi_wages, g, sensitive=PAY),
        amount("esi", "ESI (employee)", P.esi),
        amount("employer_esi", "ESI (employer)", P.employer_esi),
        Field("esi_covered", "Covered by ESI", "bool", lambda c: _b(func.coalesce(P.esi, 0) > 0), g),
        amount("professional_tax", "Professional tax", P.professional_tax),
        amount("lwf_employee", "LWF (employee)", P.lwf_employee),
        amount("lwf_employer", "LWF (employer)", P.lwf_employer),
        amount("tds", "TDS", P.tds),
        amount("social_employee", "Social insurance (employee)", P.social_employee),
        amount("social_employer", "Social insurance (employer)", P.social_employer),
        Field("employee_total", "Employee's statutory total", "number", lambda c: emp_total, g, sensitive=PAY),
        Field("employer_total", "Employer's statutory total", "number", lambda c: er_total, g, sensitive=PAY),
    ]
    return Dataset("statutory", "Statutory contributions", "One row per person per payroll month: PF, ESI, PT, LWF, "
                   "TDS and social insurance with their wages.", P, lambda c: P.employee_id, fields,
                   ["employee_name", "pay_month", "pf_wages", "employee_pf", "employer_pf", "esi", "professional_tax",
                    "tds"],
                   [{"field": "pay_month", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   joins=lambda c, stmt: stmt.outerjoin(ST, ST.employee_id == P.employee_id),
                   area="pay", hr_only=True)


def _onboarding_tasks():
    T, J, C = JourneyTask, Journey, Candidate
    g = "Task"
    open_ = ("open", "blocked")
    fields = _person_fields() + [
        Field("joiner", "Person / joiner", "text", lambda c: func.coalesce(Employee.name, C.name), g),
        Field("journey_kind", "Journey", "text", lambda c: J.kind, g, options=JOURNEY_KINDS),
        Field("journey", "Journey template", "text", lambda c: J.template_name, g),
        Field("journey_status", "Journey status", "text", lambda c: J.status, g,
              options=("active", "completed", "cancelled")),
        Field("anchor_date", "Joining / last day", "date", lambda c: J.anchor_date, g),
        Field("task", "Task", "text", lambda c: T.title, g),
        Field("owner", "Owner", "text", lambda c: T.owner, g, options=TASK_OWNERS),
        Field("assignee", "Assigned to", "text", lambda c: c.Asg.name, g),
        Field("type", "Type", "text", lambda c: T.type, g, options=STEP_TYPES),
        Field("required", "Required", "bool", lambda c: T.required, g),
        Field("status", "Status", "text", lambda c: T.status, g, options=TASK_STATUSES),
        Field("done", "Done", "bool", lambda c: _b(T.status.in_(("done", "skipped"))), g),
        Field("due_date", "Due", "date", lambda c: T.due_date, g),
        Field("overdue", "Overdue", "bool", lambda c: _b(and_(T.due_date < c.today, T.status.in_(open_))), g),
        Field("days_overdue", "Days overdue", "number",
              lambda c: case((and_(T.due_date < c.today, T.status.in_(open_)), -_days_until(c, T.due_date)),
                             else_=0.0), g, decimals=0),
        Field("done_on", "Done on", "date", lambda c: c.day(T.done_at), g),
    ]

    def joins(c, stmt):
        return (stmt.join(J, J.id == T.journey_id).outerjoin(C, C.id == J.candidate_id)
                .outerjoin(c.Asg, c.Asg.id == T.assignee_id))

    Jx = aliased(J, name="rbx_journey")
    person = select(Jx.employee_id).where(Jx.id == T.journey_id).correlate(T).scalar_subquery()
    return Dataset("onboarding_tasks", "Journey tasks (onboarding, probation, exit)", "One row per task of a "
                   "pre-boarding, onboarding, probation, confirmation or exit journey.", T, lambda c: person,
                   fields, ["joiner", "journey_kind", "task", "owner", "assignee", "due_date", "status"],
                   [{"field": "due_date", "dir": "asc"}], outer=True, joins=joins,
                   unowned=lambda c, locs: and_(J.employee_id.is_(None), C.location_id.in_(locs)),
                   note="A joiner's pre-boarding tasks come before they are an employee: the person columns are blank "
                        "and Person / joiner has the candidate's name.")


def _documents():
    D = EmployeeIdDocument
    g = "Document"
    category = case(*[(D.kind == k, v) for k, v in ID_DOCUMENT_CATEGORY.items()], else_="other")
    fields = _person_fields() + [
        Field("kind", "Document", "text", lambda c: D.kind, g, options=ID_DOCUMENT_KINDS),
        Field("category", "Category", "text", lambda c: category, g,
              options=tuple(dict.fromkeys(ID_DOCUMENT_CATEGORY.values()))),
        Field("number", "Number", "text", lambda c: D.number, g, sensitive="id_number", groupable=False,
              filterable=False),
        Field("issuing_country", "Issued by (country)", "text", lambda c: D.issuing_country, g),
        Field("issue_date", "Issued on", "date", lambda c: D.issue_date, g),
        Field("expiry_date", "Expires on", "date", lambda c: D.expiry_date, g),
        Field("days_to_expiry", "Days to expiry", "number",
              lambda c: _days_until(c, D.expiry_date), g, decimals=0),
        Field("expired", "Expired", "bool", lambda c: _b(and_(D.expiry_date.isnot(None), D.expiry_date < c.today)), g),
        Field("work_permit", "Work authorisation", "bool", lambda c: _b(D.kind.in_(WORK_AUTH_KINDS)), g),
        Field("status", "Status", "text", lambda c: D.status, g, options=ID_DOCUMENT_STATUSES),
        Field("current", "Current (not replaced)", "bool", lambda c: _b(D.superseded == False), g),  # noqa: E712
        Field("has_file", "File attached", "bool", lambda c: _b(D.file_stored.isnot(None)), g),
        Field("added_by", "Added by", "text", lambda c: D.source, g, options=("hr", "employee", "preboarding")),
        Field("added_on", "Added on", "date", lambda c: c.day(D.created_at), g),
    ]
    return Dataset("documents", "Employee documents", "One row per ID document, permit, licence or certificate in "
                   "the vault, with its expiry.", D, lambda c: D.employee_id, fields,
                   ["employee_name", "kind", "number", "expiry_date", "days_to_expiry", "status"],
                   [{"field": "expiry_date", "dir": "asc"}, {"field": "employee_name", "dir": "asc"}])


def _shifts():
    A, S = ShiftAssignment, Shift
    g = "Shift"
    fields = _person_fields() + [
        Field("shift", "Shift", "text", lambda c: S.name, g),
        Field("starts_at", "Starts", "text", lambda c: _hhmm(c, S.start_time), g),
        Field("ends_at", "Ends", "text", lambda c: _hhmm(c, S.end_time), g),
        Field("night", "Night shift", "bool", lambda c: _b(S.end_time <= S.start_time), g),
        Field("from_date", "From", "date", lambda c: A.start_date, g),
        Field("to_date", "To", "date", lambda c: A.end_date, g),
        Field("open_ended", "Until further notice", "bool", lambda c: _b(A.end_date.is_(None)), g),
        Field("current", "In force today", "bool",
              lambda c: _b(and_(A.start_date <= c.today, or_(A.end_date.is_(None), A.end_date >= c.today))), g),
        Field("assigned_on", "Assigned on", "date", lambda c: c.day(A.created_at), g),
    ]
    return Dataset("shifts", "Shift roster", "One row per shift assignment (a person on a shift for a date range).",
                   A, lambda c: A.employee_id, fields,
                   ["employee_name", "shift", "starts_at", "ends_at", "from_date", "to_date"],
                   [{"field": "from_date", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}],
                   joins=lambda c, stmt: stmt.join(S, S.id == A.shift_id),
                   note="People with no roster row work the default shift: they are not rows here.")


def _people_dates():
    E = Employee
    g = "Dates"
    fields = _person_fields() + [
        Field("date_of_birth", "Date of birth", "date", lambda c: E.date_of_birth, g, sensitive="date_of_birth"),
        Field("next_birthday", "Next birthday", "date", lambda c: _next_yearly(c, E.date_of_birth), g,
              sensitive="date_of_birth"),
        Field("turning", "Turning (age)", "number",
              lambda c: _year_of(c, _next_yearly(c, E.date_of_birth)) - _year_of(c, E.date_of_birth), g,
              sensitive="date_of_birth", groupable=True, decimals=0),
        Field("join_date", "Joined on", "date", lambda c: c.day(E.join_date), g),
        Field("next_anniversary", "Next work anniversary", "date", lambda c: _next_yearly(c, c.day(E.join_date)), g),
        Field("completing_years", "Completing (years)", "number",
              lambda c: _year_of(c, _next_yearly(c, c.day(E.join_date))) - _year_of(c, E.join_date), g,
              groupable=True, decimals=0),
        Field("probation_end", "Probation ends", "date", lambda c: E.probation_end, g),
        Field("employment_status", "Employment status", "text", lambda c: E.employment_status, g,
              options=("probation", "confirmed", "notice", "exited")),
    ]
    return Dataset("people_dates", "Birthdays and work anniversaries", "One row per person with their next "
                   "birthday and work anniversary.", E, None, fields,
                   ["employee_name", "department", "next_birthday", "next_anniversary", "completing_years"],
                   [{"field": "employee_name", "dir": "asc"}])


MOVEMENTS = ("joiner", "rejoiner", "leaver", "promotion", "transfer", "other")


def _day_before(c, col):
    if c.dialect == "sqlite":
        return func.date(col, "-1 day", type_=Date)
    return cast(col - literal(1), Date)


def _movements():
    """§78: one row per live employment-history entry (§74), with its job change when it came from one."""
    from app.models.job import KINDS as JOB_KINDS, JobChange
    from app.models.org import LegalEntity
    from app.models.workforce import EVENT_KINDS, EVENT_SOURCES, EmploymentEvent
    Ev, J = EmploymentEvent, JobChange
    g = "Movement"
    site_from, site_to = aliased(Location, name="rbx_site_from"), aliased(Location, name="rbx_site_to")
    co_from, co_to = aliased(LegalEntity, name="rbx_company_from"), aliased(LegalEntity, name="rbx_company_to")
    after = lambda k: _jtext(Ev.after, _k(k))  # noqa: E731
    before = lambda k: _jtext(Ev.before, _k(k))  # noqa: E731
    moved = or_(*[func.coalesce(after(k), before(k)).isnot(None) for k in ("department_id", "location_id", "entity_id")])
    leaving = or_(Ev.kind == "leave", cast(after("employed"), String).in_(("false", "0")))
    movement = case((Ev.kind == "hire", "joiner"), (Ev.kind == "rehire", "rejoiner"), (leaving, "leaver"),
                    (J.kind == "promotion", "promotion"), (or_(J.kind == "transfer", moved), "transfer"),
                    else_="other")
    fields = _person_fields() + [
        Field("date", "Date", "date", lambda c: case((leaving, _day_before(c, Ev.effective_date)),
                                                     else_=Ev.effective_date), g),
        Field("movement", "Movement", "text", lambda c: movement, g, options=MOVEMENTS),
        Field("effective_date", "Effective date", "date", lambda c: Ev.effective_date, g),
        Field("event", "History entry", "text", lambda c: Ev.kind, g, options=EVENT_KINDS),
        Field("from_department", "From department", "text", lambda c: before("department"), g),
        Field("to_department", "To department", "text", lambda c: after("department"), g),
        Field("from_site", "From site", "text", _name(site_from), g),
        Field("to_site", "To site", "text", _name(site_to), g),
        Field("from_company", "From company", "text", _name(co_from), g),
        Field("to_company", "To company", "text", _name(co_to), g),
        Field("from_designation", "From designation", "text", lambda c: before("designation"), g),
        Field("to_designation", "To designation", "text", lambda c: after("designation"), g),
        Field("job_change", "Job change", "text", lambda c: J.kind, g, options=JOB_KINDS),
        Field("reason", "Reason", "text", lambda c: J.reason, g, groupable=False),
        Field("source", "Source", "text", lambda c: Ev.source, g, options=EVENT_SOURCES),
        Field("recorded_on", "Recorded on", "date", lambda c: c.day(Ev.recorded_at), g),
    ]

    def joins(c, stmt):
        ids = lambda side, k: cast(_jtext(side, _k(k)), Integer)  # noqa: E731
        return (stmt.outerjoin(J, and_(Ev.ref_type == "job_change", J.id == Ev.ref_id))
                .outerjoin(site_from, site_from.id == ids(Ev.before, "location_id"))
                .outerjoin(site_to, site_to.id == ids(Ev.after, "location_id"))
                .outerjoin(co_from, co_from.id == ids(Ev.before, "entity_id"))
                .outerjoin(co_to, co_to.id == ids(Ev.after, "entity_id")))

    return Dataset("movements", "Staff movements", "One row per joining, rejoining, leaving, promotion, transfer or "
                   "other job change in the employment history (§74).", Ev, lambda c: Ev.employee_id, fields,
                   ["date", "movement", "employee_name", "from_department", "to_department", "from_site", "to_site"],
                   [{"field": "date", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}], joins=joins,
                   where=lambda c: Ev.replaced_by_id.is_(None),
                   note="A leaver counts on their last working day (the day before the leaving is dated). From / to "
                        "are the values the entry changed; the person columns are today's.")


def extra_datasets() -> list:
    global Field, Dataset, _person_fields, _b, _f
    from app.services.report_builder import Dataset, Field, _b, _f, _person_fields   # noqa: F811
    return [_overtime(), _timesheets(), _corrections(), _field_visits(), _field_days(), _field_alerts(), _hiring(), _candidates(), _requisitions(),
            _exits(), _leave_balances(), _team_metrics(), _learning(), _gate(), _visitors(), _material(), _loans(), _advances(), _salary_lines(),
            _statutory(), _onboarding_tasks(), _documents(), _shifts(), _people_dates(),
            _movements()]                                    # §78
