"""Roadmap 35 A: the report library: ready-made reports (MIS), like greytHR's.

kind "template": a report builder definition (report_builder.validate accepts it); kind "link": a screen or
file that already exists elsewhere (the statutory files, registers, tax returns), opened by its path.
"""
from __future__ import annotations

CATEGORIES = ("people", "attendance", "leave", "payroll", "statutory", "expenses", "assets", "hiring", "exit",
              "performance", "learning", "helpdesk", "field", "gate", "timesheets", "onboarding", "documents")


def _flt(fld, op, value=None):
    return {"field": fld, "op": op, **({} if value is None else {"value": value})}


def _rel(fld, period):
    return _flt(fld, "relative", period)


def _is(fld, value=True):
    return _flt(fld, "is", value)


def _in(fld, *values):
    return _flt(fld, "in", list(values))


def _asc(*keys):
    return [{"field": k, "dir": "asc"} for k in keys]


def _desc(key):
    return [{"field": key, "dir": "desc"}]


def _sum(*keys):
    return [{"fn": "sum", "field": k} for k in keys]


COUNT = {"fn": "count"}
ACTIVE = _is("employee_active")


def T(key, name, description, category, dataset, *, fields=None, filters=None, group_by=None, aggregates=None,
      sort=None, match="all", limit=None):
    d = {"dataset": dataset, "filters": filters or [], "match": match}
    if fields:
        d["fields"] = fields
    if group_by:
        d["group_by"] = [g if isinstance(g, dict) else {"field": g} for g in group_by]
        d["aggregates"] = aggregates or [COUNT]
    elif aggregates:
        d["aggregates"] = aggregates
    if sort:
        d["sort"] = sort
    if limit:
        d["limit"] = limit
    return {"key": key, "name": name, "description": description, "category": category, "kind": "template",
            "definition": d}


def L(key, name, description, category, link):
    return {"key": key, "name": name, "description": description, "category": category, "kind": "link", "link": link}


def M(field):
    return {"field": field, "bucket": "month"}


PERSON = ["employee_name", "employee_code", "department", "designation", "site"]

LIBRARY: list[dict] = [
    # ───────────────────────────── people
    T("headcount_by_designation", "Headcount by designation", "People employed now, counted by designation.",
      "people", "employees", filters=[ACTIVE], group_by=["designation"], sort=_desc("count")),
    T("headcount_by_entity", "Headcount by company and site", "People employed now by legal entity and site.",
      "people", "employees", filters=[ACTIVE], group_by=["entity", "site"], sort=_asc("entity", "site")),
    T("headcount_by_grade", "Headcount by skill grade", "People employed now by skill grade (unskilled to highly "
      "skilled).", "people", "employees", filters=[ACTIVE], group_by=["skill_grade", "department"],
      sort=_asc("skill_grade", "department")),
    T("headcount_by_employment_type", "Headcount by employment type", "Full-time, part-time, contract and intern "
      "headcount now.", "people", "employees", filters=[ACTIVE], group_by=["employment_type"], sort=_desc("count")),
    T("contract_staff_by_agency", "Contract staff by agency", "Contract workers employed now, counted by agency and "
      "site.", "people", "employees", filters=[ACTIVE, _in("employment_type", "contract")],
      group_by=["agency", "site"], sort=_asc("agency", "site")),
    T("contract_staff_list", "Contract staff list", "Every contract worker employed now with their agency.",
      "people", "employees", fields=PERSON + ["agency", "join_date"],
      filters=[ACTIVE, _in("employment_type", "contract")], sort=_asc("agency", "employee_name")),
    T("headcount_by_nationality", "Headcount by nationality", "People employed now by nationality and company.",
      "people", "employees", filters=[ACTIVE], group_by=["nationality", "entity"], sort=_desc("count")),
    T("headcount_by_manager", "Team sizes", "Direct reports per manager, for people employed now.", "people",
      "employees", filters=[ACTIVE, _flt("manager", "not_empty")], group_by=["manager"], sort=_desc("count")),
    T("employee_directory", "Employee directory", "Everyone employed now with their job, site, manager and e-mail.",
      "people", "employees", fields=PERSON + ["manager", "email", "join_date"], filters=[ACTIVE],
      sort=_asc("employee_name")),
    T("people_without_manager", "People without a manager", "People employed now with no reporting manager set.",
      "people", "employees", fields=PERSON + ["join_date"], filters=[ACTIVE, _flt("manager", "is_empty")],
      sort=_asc("department", "employee_name")),
    T("new_joiners_this_month", "New joiners this month", "Everyone who joined this month.", "people", "employees",
      fields=PERSON + ["employment_type", "join_date", "manager"], filters=[_rel("join_date", "this_month")],
      sort=_asc("join_date")),
    T("new_joiners_last_month", "New joiners last month", "Everyone who joined last month.", "people", "employees",
      fields=PERSON + ["employment_type", "join_date", "manager"], filters=[_rel("join_date", "last_month")],
      sort=_asc("join_date")),
    T("joiners_by_month", "Joiners by month this year", "People who joined each month this year, by department.",
      "people", "employees", filters=[_rel("join_date", "this_year")], group_by=[M("join_date"), "department"],
      sort=_asc("join_date__month", "department")),
    T("leavers_this_year", "Leavers this year", "Everyone whose last working day is this year.", "people",
      "employees", fields=PERSON + ["join_date", "last_working_day", "tenure_years"],
      filters=[_rel("last_working_day", "this_year")], sort=_asc("last_working_day")),
    T("leavers_by_month", "Leavers by month", "People leaving each month this year, by department.", "people",
      "employees", filters=[_rel("last_working_day", "this_year")], group_by=[M("last_working_day"), "department"],
      sort=_asc("last_working_day__month", "department")),
    T("probation_ending_next_30_days", "Probation ending in the next 30 days", "People on probation whose probation "
      "ends within 30 days.", "people", "employees", fields=PERSON + ["manager", "join_date", "probation_end"],
      filters=[_in("employment_status", "probation"), _rel("probation_end", "next_30_days")],
      sort=_asc("probation_end")),
    T("confirmations_due_this_month", "Confirmations due this month", "People still on probation whose probation "
      "ends this month.", "people", "employees", fields=PERSON + ["manager", "probation_end"],
      filters=[_in("employment_status", "probation"), _rel("probation_end", "this_month")],
      sort=_asc("probation_end")),
    T("confirmed_this_year", "Confirmed this year", "People confirmed after probation this year.", "people",
      "employees", fields=PERSON + ["join_date", "confirmed_on"], filters=[_rel("confirmed_on", "this_year")],
      sort=_asc("confirmed_on")),
    T("people_on_notice", "People on notice", "People serving notice, with their last working day.", "people",
      "employees", fields=PERSON + ["manager", "last_working_day"], filters=[_in("employment_status", "notice")],
      sort=_asc("last_working_day")),
    T("average_tenure_by_department", "Average years of service by department", "Average and longest service of "
      "the people employed now, by department.", "people", "employees", filters=[ACTIVE], group_by=["department"],
      aggregates=[COUNT, {"fn": "avg", "field": "tenure_years"}, {"fn": "max", "field": "tenure_years"}],
      sort=_asc("department")),
    T("birthdays_next_30_days", "Birthdays in the next 30 days", "People employed now with a birthday in the next "
      "30 days.", "people", "people_dates", fields=["employee_name", "department", "site", "next_birthday"],
      filters=[ACTIVE, _rel("next_birthday", "next_30_days")], sort=_asc("next_birthday")),
    T("work_anniversaries_next_30_days", "Work anniversaries in the next 30 days", "People employed now completing "
      "another year of service in the next 30 days.", "people", "people_dates",
      fields=["employee_name", "department", "site", "join_date", "next_anniversary", "completing_years"],
      filters=[ACTIVE, _rel("next_anniversary", "next_30_days"), _flt("completing_years", "gt", 0)],
      sort=_asc("next_anniversary")),
    L("attrition_dashboard", "Attrition dashboard", "Attrition rates and risk on the attrition screen.", "people",
      "/attrition"),
    L("people_analytics", "People analytics", "The headcount, joiners and leavers charts.", "people", "/analytics"),
    L("staff_movement", "Staff movement", "Opening, joiners, transfers, leavers and closing per department, site "
      "or company for any period (§74).", "people", "/workforce-reports"),
    L("headcount_on_a_date", "Headcount on a date", "Who was on the rolls on a past date, with their department, "
      "type and status that day (§74).", "people", "/workforce-reports?tab=headcount"),
    L("headcount_trend", "Headcount trend", "Opening, joiners, leavers and closing headcount each month, with a "
      "chart (§78).", "people", "/workforce-reports?tab=trend"),
    T("movements_by_month", "Movements by month", "Joiners, rejoiners, leavers, promotions and transfers each "
      "month this year.", "people", "movements", filters=[_rel("date", "this_year")],
      group_by=[M("date"), "movement"], sort=_asc("date__month", "movement")),
    T("transfers_this_year", "Transfers", "Department, site and company transfers this year, from and to.",
      "people", "movements", fields=["date", "employee_name", "employee_code", "from_department", "to_department",
                                     "from_site", "to_site", "from_company", "to_company"],
      filters=[_rel("date", "this_year"), _in("movement", "transfer")], sort=_desc("date")),
    T("promotions_this_year", "Promotions", "Promotions this year with the designation before and after.",
      "people", "movements", fields=["date", "employee_name", "employee_code", "department", "from_designation",
                                     "to_designation", "reason"],
      filters=[_rel("date", "this_year"), _in("movement", "promotion")], sort=_desc("date")),

    # ───────────────────────────── attendance
    T("absent_today", "Absent today", "People marked absent today (a day with no check-in).", "attendance",
      "attendance", fields=PERSON + ["status"], filters=[_rel("date", "today"), _in("status", "absent")],
      sort=_asc("department", "employee_name")),
    T("absent_yesterday", "Absent yesterday", "People marked absent yesterday.", "attendance", "attendance",
      fields=PERSON + ["status"], filters=[_rel("date", "yesterday"), _in("status", "absent")],
      sort=_asc("department", "employee_name")),
    T("late_today", "Late today", "People who checked in late today, with the time.", "attendance", "attendance",
      fields=PERSON + ["check_in"], filters=[_rel("date", "today"), _is("late")], sort=_asc("check_in")),
    T("late_comers_this_month", "Late comers this month", "Late days per person this month.", "attendance",
      "attendance", filters=[_rel("date", "this_month"), _is("late")], group_by=["employee_name", "department"],
      sort=_desc("count")),
    T("half_days_last_month", "Half days last month", "Every half day last month.", "attendance", "attendance",
      fields=["employee_name", "department", "date", "check_in", "check_out", "worked_hours"],
      filters=[_rel("date", "last_month"), _is("half_day")], sort=_asc("date", "employee_name")),
    T("monthly_attendance_summary", "Monthly attendance summary", "Days marked, hours worked and overtime per person "
      "last month.", "attendance", "attendance", filters=[_rel("date", "last_month")],
      group_by=["employee_name", "department"],
      aggregates=[COUNT, {"fn": "sum", "field": "worked_hours"}, {"fn": "avg", "field": "worked_hours"},
                  {"fn": "sum", "field": "overtime_hours"}], sort=_asc("department", "employee_name")),
    T("attendance_status_last_month", "Attendance by status last month", "Present, late, half, absent, weekly off "
      "and holiday days last month by department.", "attendance", "attendance",
      filters=[_rel("date", "last_month")], group_by=["department", "status"], sort=_asc("department", "status")),
    T("daily_attendance_this_week", "Daily attendance this week", "Each day of this week by status.", "attendance",
      "attendance", filters=[_rel("date", "this_week")], group_by=["date", "status"], sort=_asc("date", "status")),
    T("overtime_by_department", "Overtime by department last month", "Overtime hours worked last month by "
      "department.", "attendance", "attendance", filters=[_rel("date", "last_month"), _flt("overtime_minutes", "gt", 0)],
      group_by=["department"], aggregates=_sum("overtime_hours") + [COUNT, {"fn": "count_distinct", "field": "employee_id"}],
      sort=_desc("sum__overtime_hours")),
    T("overtime_by_person_this_month", "Overtime by person this month", "Overtime hours worked this month per "
      "person.", "attendance", "attendance", filters=[_rel("date", "this_month"), _flt("overtime_minutes", "gt", 0)],
      group_by=["employee_name", "department"], aggregates=_sum("overtime_hours") + [COUNT],
      sort=_desc("sum__overtime_hours")),
    T("missing_check_out", "Missing check-outs (last 7 days)", "Days in the last week with a check-in and no "
      "check-out.", "attendance", "attendance", fields=PERSON + ["date", "check_in"],
      filters=[_rel("date", "last_7_days"), _is("present"), _flt("check_out", "is_empty")],
      sort=_asc("date", "employee_name")),
    T("flagged_punches_last_7_days", "Flagged punches (last 7 days)", "Days with a punch flagged for a check "
      "(outside the fence, a doubtful selfie).", "attendance", "attendance",
      fields=PERSON + ["date", "check_in", "check_out"], filters=[_rel("date", "last_7_days"), _is("flagged")],
      sort=_asc("date", "employee_name")),
    T("worked_hours_by_site", "Hours worked by site and month", "Hours worked each month this year at each site.",
      "attendance", "attendance", filters=[_rel("date", "this_year")], group_by=["site", M("date")],
      aggregates=_sum("worked_hours", "overtime_hours"), sort=_asc("site", "date__month")),
    T("overtime_requests_pending", "Overtime requests waiting", "Overtime requests still waiting for a decision.",
      "attendance", "overtime", fields=PERSON + ["date", "hours", "reason", "requested_on"],
      filters=[_in("status", "pending")], sort=_asc("date")),
    T("approved_overtime_by_month", "Approved overtime by month", "Overtime hours approved each month this year, by "
      "department.", "attendance", "overtime", filters=[_rel("date", "this_year"), _in("status", "approved")],
      group_by=[M("date"), "department"], aggregates=_sum("hours", "worked_ot_hours"),
      sort=_asc("date__month", "department")),
    T("corrections_pending", "Attendance corrections waiting", "Requests to change a day's times still waiting.",
      "attendance", "attendance_corrections", fields=PERSON + ["date", "check_in", "check_out", "reason", "asked_on"],
      filters=[_in("status", "pending")], sort=_asc("date")),
    T("corrections_by_person", "Attendance corrections by person this month", "Correction requests per person this "
      "month, by status.", "attendance", "attendance_corrections", filters=[_rel("asked_on", "this_month")],
      group_by=["employee_name", "status"], sort=_desc("count")),
    T("shift_roster_today", "Shift roster in force", "Who is on which shift today (roster rows in force).",
      "attendance", "shifts", fields=PERSON + ["shift", "starts_at", "ends_at", "from_date", "to_date"],
      filters=[_is("current")], sort=_asc("shift", "employee_name")),
    T("people_per_shift", "People per shift", "Roster rows in force today, counted by shift and site.", "attendance",
      "shifts", filters=[_is("current")], group_by=["shift", "site"], sort=_asc("shift", "site")),
    L("registers_muster_roll", "Muster roll and statutory registers", "The muster roll, overtime, wages and fines "
      "registers for a month (Excel).", "attendance", "/compliance?tab=files"),

    # ───────────────────────────── leave
    T("leave_pending", "Leave requests waiting", "Leave requests waiting for the manager or HR.", "leave", "leave",
      fields=PERSON + ["leave_type", "start_date", "end_date", "days", "status", "applied_on"],
      filters=[_in("status", "pending", "pending_hr")], sort=_asc("start_date")),
    T("leave_this_month", "Leave taken this month", "Approved leave starting this month.", "leave", "leave",
      fields=PERSON + ["leave_type", "start_date", "end_date", "days"],
      filters=[_in("status", "approved"), _rel("start_date", "this_month")], sort=_asc("start_date")),
    T("leave_next_30_days", "Leave in the next 30 days", "Approved leave starting in the next 30 days.", "leave",
      "leave", fields=PERSON + ["leave_type", "start_date", "end_date", "days"],
      filters=[_in("status", "approved"), _rel("start_date", "next_30_days")], sort=_asc("start_date")),
    T("leave_by_department", "Leave by department this year", "Approved leave days this year by department and "
      "type.", "leave", "leave", filters=[_in("status", "approved"), _rel("start_date", "this_year")],
      group_by=["department", "leave_type"], aggregates=_sum("days") + [COUNT], sort=_asc("department", "leave_type")),
    T("leave_by_person", "Leave by person this year", "Approved leave days per person this year, by type.", "leave",
      "leave", filters=[_in("status", "approved"), _rel("start_date", "this_year")],
      group_by=["employee_name", "leave_type"], aggregates=_sum("days"), sort=_asc("employee_name", "leave_type")),
    T("leave_balance_by_person", "Leave balance by person", "This year's entitled, used, waiting and available "
      "days of each person, by type (43 A).", "leave", "leave_balances",
      fields=PERSON + ["leave_type", "entitled", "used", "pending", "available"],
      filters=[_is("this_year"), ACTIVE], sort=_asc("employee_name", "leave_type")),
    T("leave_that_will_lapse", "Leave that will lapse", "People with this year's leave still available, most "
      "first: what is above the carry-forward cap lapses at year end or is encashed (43 A).", "leave",
      "leave_balances", fields=PERSON + ["leave_type", "entitled", "used", "available"],
      filters=[_is("this_year"), ACTIVE, _flt("available", "gt", 0)], sort=_desc("available")),
    T("unpaid_leave_last_month", "Unpaid leave (LOP) last month", "Unpaid leave days taken last month.", "leave",
      "leave", fields=PERSON + ["leave_type", "start_date", "end_date", "days", "lop_days"],
      filters=[_in("status", "approved"), _rel("start_date", "last_month"), _flt("lop_days", "gt", 0)],
      sort=_asc("start_date")),
    T("sick_leave_by_department", "Sick leave by department this year", "Approved sick leave days this year by "
      "department.", "leave", "leave",
      filters=[_in("status", "approved"), _in("leave_type", "sick"), _rel("start_date", "this_year")],
      group_by=["department"], aggregates=_sum("days") + [COUNT], sort=_desc("sum__days")),
    T("leave_requests_by_month", "Leave requests by month", "Leave requests made each month this year, by status.",
      "leave", "leave", filters=[_rel("applied_on", "this_year")], group_by=[M("applied_on"), "status"],
      sort=_asc("applied_on__month", "status")),
    T("rejected_leave_this_year", "Rejected leave this year", "Leave requests rejected this year.", "leave", "leave",
      fields=PERSON + ["leave_type", "start_date", "days", "reason"],
      filters=[_in("status", "rejected"), _rel("start_date", "this_year")], sort=_asc("start_date")),
    T("short_leave_this_month", "Short leave this month", "Short (hourly) leave taken this month.", "leave", "leave",
      fields=PERSON + ["start_date", "hours", "status"],
      filters=[_in("leave_type", "short"), _rel("start_date", "this_month")], sort=_asc("start_date")),

    # ───────────────────────────── payroll
    T("salary_register_last_month", "Salary register last month", "Every payslip of last month with its earnings, "
      "deductions and net pay.", "payroll", "payroll",
      fields=["employee_code", "employee_name", "department", "currency", "paid_days", "lop_days", "basic", "hra",
              "allowances", "overtime_pay", "bonus", "arrears", "gross", "employee_pf", "esi", "professional_tax",
              "tds", "deductions", "reimbursement", "net"],
      filters=[_rel("pay_month", "last_month")], sort=_asc("department", "employee_name")),
    T("salary_register_this_month", "Salary register this month (drafts)", "This month's payslips so far, drafts "
      "and final.", "payroll", "payroll",
      fields=["employee_code", "employee_name", "department", "status", "currency", "paid_days", "gross", "net"],
      filters=[_rel("pay_month", "this_month")], sort=_asc("department", "employee_name")),
    T("component_totals_last_month", "Component-wise totals last month", "Each earning, deduction and employer line "
      "of last month added up.", "payroll", "salary_lines", filters=[_rel("pay_month", "last_month")],
      group_by=["kind", "component"], aggregates=_sum("amount") + [{"fn": "count_distinct", "field": "employee_id"}],
      sort=_asc("kind", "component")),
    T("earnings_by_component_this_year", "Earnings by component this year", "Each earning line this year by month.",
      "payroll", "salary_lines", filters=[_rel("pay_month", "this_year"), _in("kind", "earning", "arrears")],
      group_by=["component", M("pay_month")], aggregates=_sum("amount"), sort=_asc("component", "pay_month__month")),
    T("deductions_by_component_last_month", "Deductions by component last month", "Every deduction of last month "
      "by component and currency.", "payroll", "salary_lines",
      filters=[_rel("pay_month", "last_month"), _in("kind", "deduction")], group_by=["component", "currency"],
      aggregates=_sum("amount") + [COUNT], sort=_asc("component")),
    T("ctc_by_department", "Cost to company by department", "Last month's earnings plus the employer's "
      "contributions, by department and currency.", "payroll", "salary_lines",
      filters=[_rel("pay_month", "last_month"), _in("kind", "earning", "arrears", "employer")],
      group_by=["department", "currency"], aggregates=_sum("amount"), sort=_asc("department")),
    T("employer_cost_by_entity", "Employer contributions by company", "The employer's PF, ESI, LWF and other "
      "contributions last month, by company.", "payroll", "salary_lines",
      filters=[_rel("pay_month", "last_month"), _in("kind", "employer")], group_by=["entity", "component"],
      aggregates=_sum("amount"), sort=_asc("entity", "component")),
    T("gross_by_site", "Gross and net pay by site", "Last month's gross and net pay by site and currency.",
      "payroll", "payroll", filters=[_rel("pay_month", "last_month")], group_by=["site", "currency"],
      aggregates=_sum("gross", "net") + [COUNT], sort=_asc("site")),
    T("payroll_trend_by_month", "Payroll by month this year", "Gross pay, net pay and headcount paid each month this "
      "year.", "payroll", "payroll", filters=[_rel("pay_month", "this_year")], group_by=[M("pay_month"), "currency"],
      aggregates=_sum("gross", "net") + [COUNT], sort=_asc("pay_month__month")),
    T("below_minimum_wage", "Paid below the minimum wage", "Last month's payslips below the state's minimum wage for "
      "the grade.", "payroll", "payroll",
      fields=["employee_code", "employee_name", "department", "site", "paid_days", "basic", "gross"],
      filters=[_rel("pay_month", "last_month"), _is("below_min_wage")], sort=_asc("employee_name")),
    T("lop_report", "Loss of pay (LOP) last month", "People with unpaid days in last month's payroll.", "payroll",
      "payroll", fields=["employee_code", "employee_name", "department", "paid_days", "lop_days", "gross"],
      filters=[_rel("pay_month", "last_month"), _flt("lop_days", "gt", 0)], sort=_desc("lop_days")),
    T("overtime_pay_by_department", "Overtime pay by department", "Overtime hours and pay in last month's payroll "
      "by department.", "payroll", "payroll", filters=[_rel("pay_month", "last_month")],
      group_by=["department", "currency"], aggregates=_sum("overtime_hours", "overtime_pay"), sort=_asc("department")),
    T("bonus_paid_this_year", "Bonus paid this year", "Payslips with a bonus this year.", "payroll", "payroll",
      fields=["employee_name", "department", "pay_month", "currency", "bonus"],
      filters=[_rel("pay_month", "this_year"), _flt("bonus", "gt", 0)], sort=_asc("pay_month", "employee_name")),
    T("arrears_paid_this_year", "Arrears paid this year", "Payslips with salary arrears this year.", "payroll",
      "payroll", fields=["employee_name", "department", "pay_month", "currency", "arrears"],
      filters=[_rel("pay_month", "this_year"), _flt("arrears", "gt", 0)], sort=_asc("pay_month", "employee_name")),
    T("reimbursements_with_salary", "Reimbursements paid with salary", "Expense claims paid back with last month's "
      "salary.", "payroll", "salary_lines", fields=["employee_name", "department", "component", "amount", "currency"],
      filters=[_rel("pay_month", "last_month"), _in("kind", "reimbursement")], sort=_asc("employee_name")),
    T("draft_payslips", "Payslips not finalised", "Payslips still in draft.", "payroll", "payroll",
      fields=["employee_name", "department", "pay_month", "gross", "net"], filters=[_in("status", "draft")],
      sort=_asc("pay_month", "employee_name")),
    T("contractor_statements_by_agency", "Contractor statements by agency", "Last month's contract staff pay by "
      "agency.", "payroll", "payroll", filters=[_rel("pay_month", "last_month"), _is("contractor")],
      group_by=["agency", "currency"], aggregates=_sum("gross", "net") + [COUNT], sort=_asc("agency")),
    T("average_salary_by_department", "Average monthly salary by department", "Average and highest monthly salary "
      "of the people employed now, by department.", "payroll", "employees", filters=[ACTIVE],
      group_by=["department"], aggregates=[COUNT, {"fn": "avg", "field": "monthly_salary"},
                                           {"fn": "max", "field": "monthly_salary"}], sort=_asc("department")),
    T("daily_and_hourly_rated", "Daily and hourly rated workers", "People paid by the day or hour, with their rate.",
      "payroll", "employees", fields=PERSON + ["pay_basis", "pay_rate"],
      filters=[ACTIVE, _in("pay_basis", "daily", "hourly")], sort=_asc("pay_basis", "employee_name")),
    T("active_loans", "Loans and advances being recovered", "Every active loan or advance with its balance.",
      "payroll", "loans", fields=["employee_name", "department", "kind", "amount", "instalment", "recovered",
                                  "balance", "instalments_left", "starts"],
      filters=[_in("status", "active")], sort=_asc("employee_name")),
    T("loans_by_kind", "Loan balances by kind", "Active loans and advances, counted and added up by kind.", "payroll",
      "loans", filters=[_in("status", "active")], group_by=["kind"], aggregates=_sum("amount", "balance") + [COUNT],
      sort=_asc("kind")),
    T("salary_advances_waiting", "Salary advances waiting", "Salary advance requests waiting for a decision.",
      "payroll", "salary_advances", fields=["employee_name", "department", "pay_month", "amount", "reason", "asked_on"],
      filters=[_in("status", "requested")], sort=_asc("asked_on")),
    T("salary_advances_paid", "Salary advances paid this year", "Salary advances paid this year, by month.",
      "payroll", "salary_advances", filters=[_in("status", "paid"), _rel("paid_on", "this_year")],
      group_by=[M("paid_on"), "currency"], aggregates=_sum("approved_amount") + [COUNT], sort=_asc("paid_on__month")),
    L("payroll_run_file", "Payroll run (Excel)", "A payroll run's full sheet, from Run payroll.", "payroll",
      "/payroll?tab=run"),
    L("bank_transfer_file", "Bank transfer (NEFT) file", "The month's salary bank file for the bank's upload.",
      "payroll", "/compliance?tab=files"),
    L("cash_register", "Cash salary register", "People paid in cash and the amounts.", "payroll",
      "/compliance?tab=files"),
    L("released_salaries_file", "Released salaries file", "Held salaries released later, as a bank file.", "payroll",
      "/payroll?tab=holds"),
    L("payouts", "Payouts", "Salary payouts and their bank references.", "payroll", "/payroll?tab=payouts"),
    L("bonus_register", "Bonus register", "The statutory bonus for the year (Excel).", "payroll",
      "/compliance?tab=bonus"),
    L("gulf_wage_files", "WPS, Mudad and GOSI files", "The Gulf salary files (UAE WPS SIF, Saudi Mudad and GOSI).",
      "payroll", "/compliance?tab=files"),

    # ───────────────────────────── statutory
    T("pf_summary_by_month", "PF summary by month", "PF wages and contributions each month this year.", "statutory",
      "statutory", filters=[_rel("pay_month", "this_year"), _flt("employee_pf", "gt", 0)],
      group_by=[M("pay_month"), "entity"], aggregates=_sum("pf_wages", "employee_pf", "employer_pf") + [COUNT],
      sort=_asc("pay_month__month", "entity")),
    T("pf_register_last_month", "PF register last month", "Each member's UAN, PF wages and contributions last "
      "month.", "statutory", "statutory",
      fields=["employee_code", "employee_name", "uan", "pf_wages", "employee_pf", "employer_pf"],
      filters=[_rel("pay_month", "last_month"), _flt("employee_pf", "gt", 0)], sort=_asc("employee_name")),
    T("esi_summary_by_month", "ESI summary by month", "ESI wages and contributions each month this year.",
      "statutory", "statutory", filters=[_rel("pay_month", "this_year"), _is("esi_covered")],
      group_by=[M("pay_month"), "entity"], aggregates=_sum("esi_wages", "esi", "employer_esi") + [COUNT],
      sort=_asc("pay_month__month", "entity")),
    T("esi_register_last_month", "ESI register last month", "Each insured person's IP number, ESI wages and "
      "contributions last month.", "statutory", "statutory",
      fields=["employee_code", "employee_name", "esic_ip", "esi_wages", "esi", "employer_esi"],
      filters=[_rel("pay_month", "last_month"), _is("esi_covered")], sort=_asc("employee_name")),
    T("pt_summary_by_site", "Professional tax by site and month", "Professional tax deducted each month this year at "
      "each site (PT is by state).", "statutory", "statutory",
      filters=[_rel("pay_month", "this_year"), _flt("professional_tax", "gt", 0)], group_by=["site", M("pay_month")],
      aggregates=_sum("professional_tax") + [COUNT], sort=_asc("site", "pay_month__month")),
    T("lwf_summary", "Labour welfare fund by site and month", "LWF deducted and paid by the employer, by site "
      "and month.", "statutory", "statutory", match="any",
      filters=[_flt("lwf_employee", "gt", 0), _flt("lwf_employer", "gt", 0)], group_by=["site", M("pay_month")],
      aggregates=_sum("lwf_employee", "lwf_employer") + [COUNT], sort=_asc("site", "pay_month__month")),
    T("tds_summary_by_month", "TDS by month", "Salary TDS deducted each month this year, by company.", "statutory",
      "statutory", filters=[_rel("pay_month", "this_year"), _flt("tds", "gt", 0)], group_by=[M("pay_month"), "entity"],
      aggregates=_sum("tds") + [COUNT], sort=_asc("pay_month__month", "entity")),
    T("tds_by_person_this_year", "TDS by person this year", "Salary TDS deducted per person this year.", "statutory",
      "statutory", filters=[_rel("pay_month", "this_year")], group_by=["employee_name", "employee_code"],
      aggregates=_sum("gross", "tds"), sort=_desc("sum__tds")),
    T("missing_uan", "PF members without a UAN", "People with PF deducted last month who have no UAN (left out of "
      "the ECR).", "statutory", "statutory", fields=["employee_code", "employee_name", "department", "site"],
      filters=[_rel("pay_month", "last_month"), _flt("employee_pf", "gt", 0), _is("has_uan", False)],
      sort=_asc("employee_name")),
    T("missing_esic_ip", "ESI members without an IP number", "People covered by ESI last month who have no ESIC IP "
      "number.", "statutory", "statutory", fields=["employee_code", "employee_name", "department", "site"],
      filters=[_rel("pay_month", "last_month"), _is("esi_covered"), _is("has_esic_ip", False)],
      sort=_asc("employee_name")),
    T("statutory_totals_by_company", "Statutory totals by company", "Employee and employer statutory contributions "
      "last month, by company.", "statutory", "statutory", filters=[_rel("pay_month", "last_month")],
      group_by=["entity", "currency"], aggregates=_sum("employee_total", "employer_total") + [COUNT],
      sort=_asc("entity")),
    T("social_insurance_by_company", "Social insurance (Gulf) by month", "GOSI / GPSSA contributions each month this "
      "year, by company.", "statutory", "statutory",
      filters=[_rel("pay_month", "this_year"), _flt("social_employer", "gt", 0)], group_by=["entity", M("pay_month")],
      aggregates=_sum("social_employee", "social_employer"), sort=_asc("entity", "pay_month__month")),
    L("pf_ecr_file", "PF ECR file", "The EPFO electronic challan cum return to upload.", "statutory",
      "/compliance?tab=files"),
    L("esic_contribution_file", "ESIC contribution file", "The ESIC monthly contribution upload.", "statutory",
      "/compliance?tab=files"),
    L("pt_summary_file", "Professional tax summary", "The month's PT by state for the PT return.", "statutory",
      "/compliance?tab=dues"),
    L("statutory_dues", "Statutory dues and challans", "PF, ESI, PT, LWF and TDS dues with their challans.",
      "statutory", "/compliance?tab=dues"),
    L("form_24q", "24Q salary TDS (quarterly)", "The quarter's salary TDS per person for the 24Q return.",
      "statutory", "/tax/admin?tab=yearend"),
    L("form_16_part_b", "Form 16 Part B", "The year's salary, exemptions, deductions and tax per person.",
      "statutory", "/tax/admin?tab=yearend"),
    L("tds_certificates", "TDS certificates (Form 16 / 130)", "The certificates from TRACES, uploaded per person.",
      "statutory", "/tax/admin?tab=certs"),
    L("contractor_challans", "Contractor PF / ESI challans", "Each agency's monthly PF and ESI challans.",
      "statutory", "/compliance?tab=contractors"),
    L("minimum_wages", "Minimum wages", "The minimum wage by state and skill grade.", "statutory",
      "/compliance?tab=wages"),
    L("pt_lwf_rates", "PT and LWF rates", "Professional tax slabs and LWF amounts by state.", "statutory",
      "/compliance?tab=rates"),

    # ───────────────────────────── expenses
    T("claims_waiting", "Expense claims waiting", "Claims submitted and waiting for the manager or HR.", "expenses",
      "expenses", fields=PERSON + ["title", "status", "currency", "total", "submitted_on"],
      filters=[_in("status", "submitted", "pending_hr")], sort=_asc("submitted_on")),
    T("claims_by_status", "Expense claims by status this year", "Claims this year counted and added up by status.",
      "expenses", "expenses", filters=[_rel("created_on", "this_year")], group_by=["status", "currency"],
      aggregates=_sum("total", "approved_total") + [COUNT], sort=_asc("status")),
    T("claims_by_department", "Expenses by department this month", "Approved and paid claims this month by "
      "department.", "expenses", "expenses",
      filters=[_rel("submitted_on", "this_month"), _in("status", "approved", "paid")],
      group_by=["department", "currency"], aggregates=_sum("approved_total") + [COUNT], sort=_asc("department")),
    T("claims_paid_last_month", "Claims paid last month", "Every claim paid last month.", "expenses", "expenses",
      fields=PERSON + ["title", "currency", "approved_total", "advance_offset", "payable", "paid_on"],
      filters=[_rel("paid_on", "last_month")], sort=_asc("paid_on")),
    T("top_claimants_this_year", "Top claimants this year", "Approved claim amounts per person this year.",
      "expenses", "expenses", filters=[_rel("submitted_on", "this_year"), _in("status", "approved", "paid")],
      group_by=["employee_name", "currency"], aggregates=_sum("approved_total") + [COUNT],
      sort=_desc("sum__approved_total"), limit=50),
    T("trip_claims_this_year", "Travel claims this year", "Claims made for a trip this year.", "expenses",
      "expenses", fields=PERSON + ["title", "status", "currency", "total", "approved_total"],
      filters=[_is("for_trip"), _rel("created_on", "this_year")], sort=_asc("employee_name")),
    T("claims_by_month", "Expense claims by month", "Claims submitted each month this year.", "expenses", "expenses",
      filters=[_rel("submitted_on", "this_year")], group_by=[M("submitted_on"), "currency"],
      aggregates=_sum("total", "approved_total") + [COUNT], sort=_asc("submitted_on__month")),

    # ───────────────────────────── assets
    T("assets_in_stock", "Assets in stock", "Assets not given to anyone, by site.", "assets", "assets",
      fields=["tag", "asset_name", "category", "condition", "asset_site", "purchase_date"],
      filters=[_in("status", "in_stock")], sort=_asc("asset_site", "tag")),
    T("assets_by_category", "Assets by category and status", "Every asset counted by category and status.",
      "assets", "assets", group_by=["category", "status"], sort=_asc("category", "status")),
    T("assets_by_department", "Assets held by department", "Assigned assets counted by the holder's department.",
      "assets", "assets", filters=[_is("assigned")], group_by=["department", "category"],
      sort=_asc("department", "category")),
    T("warranty_ending_next_30_days", "Warranty ending in the next 30 days", "Assets whose warranty ends within 30 "
      "days.", "assets", "assets", fields=["tag", "asset_name", "category", "employee_name", "warranty_end"],
      filters=[_rel("warranty_end", "next_30_days")], sort=_asc("warranty_end")),
    T("amc_ending_next_30_days", "AMC ending in the next 30 days", "Assets whose maintenance contract ends within 30 "
      "days.", "assets", "assets", fields=["tag", "asset_name", "category", "asset_site", "amc_end"],
      filters=[_rel("amc_end", "next_30_days")], sort=_asc("amc_end")),
    T("assets_not_acknowledged", "Assets not acknowledged", "Assigned assets the holder hasn't acknowledged yet.",
      "assets", "assets", fields=["tag", "asset_name", "employee_name", "department", "assigned_on"],
      filters=[_is("assigned"), _is("acknowledged", False)], sort=_asc("assigned_on")),
    T("assets_due_back_next_30_days", "Assets due back in the next 30 days", "Assigned assets due to be returned "
      "within 30 days.", "assets", "assets", fields=["tag", "asset_name", "employee_name", "expected_return"],
      filters=[_rel("expected_return", "next_30_days")], sort=_asc("expected_return")),
    T("assets_with_leavers", "Assets still with leavers", "Assets assigned to people who have left.", "assets",
      "assets", fields=["tag", "asset_name", "category", "employee_name", "employee_code", "assigned_on"],
      filters=[_is("assigned"), _is("employee_active", False)], sort=_asc("employee_name")),
    T("asset_cost_by_category", "Asset cost by category", "Purchase cost of the assets by category and currency.",
      "assets", "assets", group_by=["category", "currency"], aggregates=_sum("cost") + [COUNT],
      sort=_asc("category")),
    L("asset_register", "Asset register", "The full asset register with its history.", "assets", "/asset-register"),

    # ───────────────────────────── hiring
    T("open_applications_by_vacancy", "Open applications by vacancy", "Applications still open, by vacancy and "
      "stage.", "hiring", "hiring", filters=[_is("open")], group_by=["vacancy", "stage"], sort=_asc("vacancy", "stage")),
    T("applications_by_source", "Applications by source this year", "Where this year's applications came from.",
      "hiring", "hiring", filters=[_rel("applied_on", "this_year")], group_by=["source"], sort=_desc("count")),
    T("applications_by_stage", "Hiring funnel", "Applications this year counted by stage.", "hiring", "hiring",
      filters=[_rel("applied_on", "this_year")], group_by=["stage"], sort=_desc("count")),
    T("applications_by_month", "Applications by month", "Applications received each month this year by site.",
      "hiring", "hiring", filters=[_rel("applied_on", "this_year")], group_by=[M("applied_on"), "vacancy_site"],
      sort=_asc("applied_on__month", "vacancy_site")),
    T("stuck_applications", "Applications stuck for a week", "Open applications in the same stage for more than 7 "
      "days.", "hiring", "hiring", fields=["applicant", "vacancy", "stage", "stage_on", "days_in_stage", "recruiter"],
      filters=[_is("open"), _flt("days_in_stage", "gt", 7)], sort=_desc("days_in_stage")),
    T("selected_this_month", "Selected this month", "Applications moved to selected this month.", "hiring", "hiring",
      fields=["applicant", "vacancy", "vacancy_site", "source", "score", "stage_on"],
      filters=[_in("stage", "selected"), _rel("stage_on", "this_month")], sort=_asc("stage_on")),
    T("joining_next_30_days", "Joining in the next 30 days", "Candidates on their way in who join within 30 days.",
      "hiring", "candidates", fields=["candidate", "job", "joining_department", "joining_site", "joining_date",
                                      "status", "offer_status"],
      filters=[_is("on_the_way"), _rel("joining_date", "next_30_days")], sort=_asc("joining_date")),
    T("offers_waiting", "Offers waiting for an answer", "Candidates whose latest offer is sent and not answered.",
      "hiring", "candidates", fields=["candidate", "job", "joining_site", "joining_date", "offer_status"],
      filters=[_in("offer_status", "sent")], sort=_asc("joining_date")),
    T("offers_declined", "Offers declined or dropped this year", "Candidates who declined, let the offer lapse or "
      "were dropped this year.", "hiring", "candidates",
      fields=["candidate", "job", "joining_site", "status", "drop_reason", "selected_on"],
      filters=[_in("status", "declined", "expired", "dropped"), _rel("selected_on", "this_year")],
      sort=_asc("selected_on")),
    T("open_requisitions", "Open requisitions", "Requisitions waiting for approval or approved and not filled.",
      "hiring", "requisitions", fields=["number", "job", "for_department", "for_site", "headcount", "status",
                                        "needed_by", "employee_name"],
      filters=[_in("status", "pending", "approved")], sort=_asc("needed_by")),
    T("late_requisitions", "Requisitions past their date", "Open requisitions past the needed-by date.", "hiring",
      "requisitions", fields=["number", "job", "for_site", "headcount", "needed_by", "status"],
      filters=[_is("late")], sort=_asc("needed_by")),
    T("headcount_requested_by_site", "Headcount asked by site", "Approved headcount by site and job.", "hiring",
      "requisitions", filters=[_in("status", "approved", "filled")], group_by=["for_site", "job"],
      aggregates=_sum("headcount") + [COUNT], sort=_asc("for_site", "job")),
    L("hiring_reports", "Hiring reports", "Time to hire, source quality and the funnel on the hiring screen.",
      "hiring", "/hiring/reports"),
    L("time_per_stage", "Time per hiring stage", "Average days in each hiring stage, then offer and joining (§74).",
      "hiring", "/hiring/reports#stage-times"),

    # ───────────────────────────── exit
    T("exits_open", "Exits in progress", "Resignations and exits not completed yet.", "exit", "exits",
      fields=PERSON + ["kind", "status", "asked_on", "last_day", "shortfall_days"], filters=[_is("open")],
      sort=_asc("last_day")),
    T("attrition_by_month", "Attrition by month", "People leaving each month this year (last day agreed), by kind.",
      "exit", "exits", filters=[_rel("last_day", "this_year"), _in("status", "approved", "completed")],
      group_by=[M("last_day"), "kind"], sort=_asc("last_day__month", "kind")),
    T("exits_by_reason", "Exits by reason this year", "Why people left this year.", "exit", "exits",
      filters=[_rel("asked_on", "this_year"), _in("status", "approved", "completed")], group_by=["reason"],
      sort=_desc("count")),
    T("exits_by_department", "Exits by department this year", "Exits this year by department and kind.", "exit",
      "exits", filters=[_rel("asked_on", "this_year"), _in("status", "approved", "completed")],
      group_by=["department", "kind"], sort=_asc("department", "kind")),
    T("notice_shortfall", "Short notice", "Exits with notice not served in full, and what was done about it.",
      "exit", "exits", fields=PERSON + ["notice_days", "last_day", "shortfall_days", "shortfall"],
      filters=[_flt("shortfall_days", "gt", 0)], sort=_asc("last_day")),
    T("ff_pending", "Full & final not settled", "Approved or completed exits whose full & final isn't approved.",
      "exit", "exits", fields=PERSON + ["last_day", "status", "ff_status"],
      filters=[_in("status", "approved", "completed"), _is("ff_done", False)], sort=_asc("last_day")),
    T("ff_paid_by_month", "Full & final by month", "Approved full & final settlements each month this year.",
      "exit", "exits", filters=[_rel("ff_approved_on", "this_year")], group_by=[M("ff_approved_on"), "ff_currency"],
      aggregates=_sum("ff_amount") + [COUNT], sort=_asc("ff_approved_on__month")),
    T("exit_interviews_missing", "Exit interviews not done", "Completed exits without an exit interview.", "exit",
      "exits", fields=PERSON + ["kind", "last_day"], filters=[_in("status", "completed"), _is("interviewed", False)],
      sort=_asc("last_day")),
    T("access_not_ended", "Leavers whose access is still on", "Completed exits where access was not turned off.",
      "exit", "exits", fields=PERSON + ["last_day"], filters=[_in("status", "completed"), _is("access_off", False)],
      sort=_asc("last_day")),
    L("full_final_and_gratuity", "Full & final and gratuity", "The F&F settlement with gratuity and leave "
      "encashment.", "exit", "/compliance?tab=fnf"),

    # ───────────────────────────── performance
    T("ratings_distribution", "Rating distribution", "Review forms counted by final rating.", "performance",
      "reviews", filters=[_flt("final_rating", "not_empty")], group_by=["cycle", "final_rating"],
      sort=_asc("cycle", "final_rating")),
    T("reviews_pending", "Reviews not finished", "Review forms still with the person or the manager.",
      "performance", "reviews", fields=PERSON + ["manager", "cycle", "status"],
      filters=[_in("status", "self", "manager", "ready")], sort=_asc("cycle", "status", "employee_name")),
    T("average_score_by_department", "Average review score by department", "Average overall score and rating by "
      "department.", "performance", "reviews", group_by=["cycle", "department"],
      aggregates=[COUNT, {"fn": "avg", "field": "overall_score"}, {"fn": "avg", "field": "final_rating"}],
      sort=_asc("cycle", "department")),
    T("reviews_not_acknowledged", "Released reviews not acknowledged", "Released review forms the person hasn't "
      "acknowledged.", "performance", "reviews", fields=PERSON + ["cycle", "final_rating"],
      filters=[_is("released"), _is("acknowledged", False)], sort=_asc("employee_name")),
    T("reviews_disagreed", "Reviews disagreed with", "Review forms where the person disagreed.", "performance",
      "reviews", fields=PERSON + ["manager", "cycle", "final_rating"], filters=[_is("disagreed")],
      sort=_asc("employee_name")),
    T("high_potential", "High-potential people", "People rated high potential.", "performance", "reviews",
      fields=PERSON + ["cycle", "overall_score", "final_rating"], filters=[_in("potential", "high")],
      sort=_asc("employee_name")),

    # ───────────────────────────── learning
    T("courses_overdue", "Overdue courses", "Courses past their due date and not passed.", "learning", "learning",
      fields=PERSON + ["course", "status", "due_on"], filters=[_is("overdue")], sort=_asc("due_on")),
    T("completion_by_course", "Completion by course", "Course assignments by course and status.", "learning",
      "learning", group_by=["course", "status"], sort=_asc("course", "status")),
    T("safety_induction_pending", "Safety induction not done", "People with a course needed before work still "
      "open.", "learning", "learning", fields=PERSON + ["course", "status", "due_on"],
      filters=[_is("required_before_work"), _is("open")], sort=_asc("due_on")),
    T("certifications_lapsing_next_30_days", "Certifications lapsing in the next 30 days", "Passes that stop being "
      "valid within 30 days.", "learning", "learning", fields=PERSON + ["course", "completed_on", "valid_until"],
      filters=[_rel("valid_until", "next_30_days")], sort=_asc("valid_until")),
    T("certifications_lapsed", "Lapsed certifications", "Passes no longer valid.", "learning", "learning",
      fields=PERSON + ["course", "valid_until"], filters=[_is("lapsed")], sort=_asc("valid_until")),
    T("courses_completed_this_month", "Courses completed this month", "Courses passed this month.", "learning",
      "learning", fields=PERSON + ["course", "score", "completed_on", "certificate"],
      filters=[_rel("completed_on", "this_month"), _is("completed")], sort=_asc("completed_on")),
    T("average_score_by_course", "Average score by course", "Average score and attempts of the passed courses.",
      "learning", "learning", filters=[_is("completed")], group_by=["course"],
      aggregates=[COUNT, {"fn": "avg", "field": "score"}, {"fn": "avg", "field": "attempts"}], sort=_asc("course")),
    L("learning_report", "Learning report", "Course completion on the learning admin screen.", "learning",
      "/learning/admin?tab=report"),

    # ───────────────────────────── helpdesk
    T("open_tickets_by_priority", "Open tickets by priority", "Tickets still open by priority and category.",
      "helpdesk", "helpdesk", filters=[_is("open")], group_by=["priority", "category"], sort=_asc("priority")),
    T("sla_breaches", "SLA breaches", "Tickets answered or resolved late.",
      "helpdesk", "helpdesk", fields=["number", "subject", "category", "assignee", "created_on", "resolved_on"],
      match="any", filters=[_is("response_breached"), _is("resolution_breached")], sort=_asc("created_on")),
    T("resolution_time_by_category", "Resolution time by category", "Average hours to resolve, by category, this "
      "year.", "helpdesk", "helpdesk", filters=[_rel("resolved_on", "this_year")], group_by=["category"],
      aggregates=[COUNT, {"fn": "avg", "field": "hours_to_resolve"}], sort=_asc("category")),
    T("open_tickets_by_assignee", "Open tickets by assignee", "Open tickets per person handling them.", "helpdesk",
      "helpdesk", filters=[_is("open")], group_by=["assignee"], sort=_desc("count")),
    T("ticket_ratings", "Ticket ratings by category", "Average rating of resolved tickets this year.", "helpdesk",
      "helpdesk", filters=[_flt("rating", "not_empty"), _rel("created_on", "this_year")], group_by=["category"],
      aggregates=[COUNT, {"fn": "avg", "field": "rating"}], sort=_asc("category")),
    T("tickets_by_month", "Tickets by month", "Tickets raised each month this year by category.", "helpdesk",
      "helpdesk", filters=[_rel("created_on", "this_year")], group_by=[M("created_on"), "category"],
      sort=_asc("created_on__month", "category")),

    # ───────────────────────────── field
    T("field_visits_today", "Field visits today", "Every visit started today.", "field", "field_visits",
      fields=["employee_name", "place", "status", "hours", "distance_m"], filters=[_rel("day", "today")],
      sort=_asc("employee_name")),
    T("field_visits_by_person", "Field visits by person this month", "Visits and hours at places per person this "
      "month.", "field", "field_visits", filters=[_rel("day", "this_month")], group_by=["employee_name"],
      aggregates=[COUNT, {"fn": "sum", "field": "hours"}, {"fn": "count_distinct", "field": "place"}],
      sort=_desc("count")),
    T("field_visits_not_ended", "Field visits not ended", "Visits started and never ended, last 30 days.", "field",
      "field_visits", fields=["employee_name", "day", "place"],
      filters=[_in("status", "not_ended", "open"), _rel("day", "last_30_days")], sort=_asc("day")),
    T("field_visits_outside_place", "Visits started away from the place", "Visits started outside the place's "
      "radius, last 30 days.", "field", "field_visits", fields=["employee_name", "day", "place", "distance_m"],
      filters=[_is("outside_radius"), _rel("day", "last_30_days")], sort=_desc("distance_m")),
    T("field_visits_by_place", "Visits by place this month", "How often each place was visited this month.",
      "field", "field_visits", filters=[_rel("day", "this_month")], group_by=["place"],
      aggregates=[COUNT, {"fn": "sum", "field": "hours"}], sort=_desc("count")),
    T("field_km_by_day", "Km per day", "Each field person's km per day, last 30 days.", "field", "field_days",
      fields=["employee_name", "day", "km", "visits", "no_location_min"], filters=[_rel("day", "last_30_days")],
      sort=_asc("day", "employee_name")),
    T("field_km_by_person", "Km by person this month", "Total km and days with a location per person this month.",
      "field", "field_days", filters=[_rel("day", "this_month")], group_by=["employee_name"],
      aggregates=[{"fn": "sum", "field": "km"}, COUNT, {"fn": "sum", "field": "no_location_min"}],
      sort=_desc("sum__km")),
    T("field_no_location_time", "No-location time on duty", "Minutes on duty with no location (GPS off, no signal or "
      "the phone off) per person, last 30 days.", "field", "field_days", filters=[_rel("day", "last_30_days")],
      group_by=["employee_name"], aggregates=[{"fn": "sum", "field": "no_location_min"}, COUNT],
      sort=_desc("sum__no_location_min")),
    T("field_alerts_by_kind", "Field alerts by kind", "GPS alerts per person and kind this month.", "field",
      "field_alerts", filters=[_rel("day", "this_month"), _in("kind", "out_of_area", "no_location", "long_stop",
                                                              "mock", "stopped")],
      group_by=["employee_name", "kind"], sort=_asc("employee_name", "kind")),
    L("field_team_live", "Live map", "Everyone on duty on one map, with alerts.", "field", "/field/team?tab=live"),
    L("field_team_visits", "Field team screen", "The day map, visits and kilometres on the field team screen.",
      "field", "/field/team?tab=visits"),

    # ───────────────────────────── gate
    T("gate_passes_today", "Gate passes today", "Every gate pass for today.", "gate", "gate",
      fields=["employee_name", "department", "kind", "status", "planned_out", "planned_back", "minutes_out"],
      filters=[_rel("day", "today")], sort=_asc("planned_out")),
    T("gate_not_back", "Not back through the gate", "People who went out on a pass and are not back, last 7 days.",
      "gate", "gate", fields=["employee_name", "department", "day", "planned_back", "approver"],
      filters=[_is("not_back"), _rel("day", "last_7_days")], sort=_asc("day")),
    T("gate_passes_by_department", "Gate passes by department this month", "Gate passes and minutes out this month, "
      "by department and kind.", "gate", "gate", filters=[_rel("day", "this_month"), _is("went_out")],
      group_by=["department", "kind"], aggregates=[COUNT, {"fn": "sum", "field": "minutes_out"}],
      sort=_asc("department", "kind")),
    T("gate_over_allowance", "Gate passes over the allowance", "Personal passes this month beyond the short-leave "
      "allowance.", "gate", "gate", fields=["employee_name", "department", "day", "minutes_out"],
      filters=[_is("over_allowance"), _rel("day", "this_month")], sort=_asc("day")),
    T("visitors_today", "Visitors today", "Visitors at the gate today.", "gate", "visitors",
      fields=["visitor", "company", "purpose", "status", "employee_name", "visit_site", "minutes_inside"],
      filters=[_rel("visit_date", "today")], sort=_asc("visitor")),
    T("visitors_by_host", "Visitors by host this month", "Visitors this month per host.", "gate", "visitors",
      filters=[_rel("visit_date", "this_month"), _is("came_in")], group_by=["employee_name"],
      aggregates=[COUNT, {"fn": "sum", "field": "people"}], sort=_desc("count")),
    T("material_overdue", "Material not back on time", "Returnable material passes past their due-back date.",
      "gate", "material_passes", fields=["number", "party", "items", "expected_back", "employee_name", "pass_site"],
      filters=[_is("overdue")], sort=_asc("expected_back")),
    T("material_out", "Material out of the gate", "Material passes out and not fully back.", "gate",
      "material_passes", fields=["number", "kind", "party", "status", "out_on", "expected_back"],
      filters=[_in("status", "out", "part_back")], sort=_asc("out_on")),
    L("gate_records", "Gate records", "The gate's in / out records on the gate screen.", "gate", "/gate?tab=records"),

    # ───────────────────────────── timesheets
    T("timesheets_signed_last_month", "Timesheets signed for last month", "Who has last month's timesheet signed "
      "off, and by whom.", "timesheets", "timesheets", fields=PERSON + ["signed_by", "signed_on"],
      filters=[_rel("pay_month", "last_month")], sort=_asc("department", "employee_name")),
    T("signoffs_by_month", "Timesheet sign-offs by month", "Signed-off timesheets each month this year by "
      "department.", "timesheets", "timesheets", filters=[_rel("pay_month", "this_year")],
      group_by=[M("pay_month"), "department"], sort=_asc("pay_month__month", "department")),
    T("signoffs_by_signer", "Timesheet sign-offs by signer", "Timesheets signed this year per signer.",
      "timesheets", "timesheets", filters=[_rel("signed_on", "this_year")], group_by=["signed_by"],
      sort=_desc("count")),
    T("corrections_decided_last_month", "Corrections decided last month", "Attendance corrections decided last "
      "month and how long they took.", "timesheets", "attendance_corrections",
      filters=[_rel("decided_on", "last_month")], group_by=["status", "decided_by"],
      aggregates=[COUNT, {"fn": "avg", "field": "days_to_decide"}], sort=_asc("status", "decided_by")),
    L("timesheet_sign_off", "Monthly timesheet sign-off", "Sign off each person's month on the timesheets screen.",
      "timesheets", "/timesheets"),
    L("timesheet_report", "Timesheet report (Excel)", "The day-by-day timesheet download on the reports screen.",
      "timesheets", "/reports"),

    # ───────────────────────────── onboarding
    T("onboarding_tasks_overdue", "Onboarding tasks overdue", "Pre-boarding and onboarding tasks past their due "
      "date.", "onboarding", "onboarding_tasks",
      fields=["joiner", "journey_kind", "task", "owner", "assignee", "due_date", "days_overdue"],
      filters=[_is("overdue"), _in("journey_kind", "preboarding", "onboarding")], sort=_desc("days_overdue")),
    T("open_tasks_by_owner", "Open journey tasks by owner", "Open tasks counted by owner (HR, IT, admin, ...) and "
      "journey.", "onboarding", "onboarding_tasks", filters=[_in("status", "open", "blocked")],
      group_by=["owner", "journey_kind"], sort=_asc("owner", "journey_kind")),
    T("journey_tasks_next_30_days", "Journey tasks due in the next 30 days", "Open tasks due within 30 days.",
      "onboarding", "onboarding_tasks", fields=["joiner", "journey_kind", "task", "owner", "assignee", "due_date"],
      filters=[_rel("due_date", "next_30_days"), _in("status", "open", "blocked")], sort=_asc("due_date")),
    T("exit_clearance_pending", "Exit clearance pending", "Exit journey tasks not done yet.", "onboarding",
      "onboarding_tasks", fields=["joiner", "task", "owner", "assignee", "due_date", "status"],
      filters=[_in("journey_kind", "exit"), _is("done", False)], sort=_asc("due_date")),
    T("candidates_in_preboarding", "Joiners in pre-boarding", "Candidates filling their pre-boarding forms or ready "
      "to join.", "onboarding", "candidates", fields=["candidate", "job", "joining_site", "joining_date", "status"],
      filters=[_in("status", "preboarding", "ready")], sort=_asc("joining_date")),
    T("onboarding_completion", "Onboarding completion by journey", "Onboarding tasks by journey template and "
      "status.", "onboarding", "onboarding_tasks", filters=[_in("journey_kind", "onboarding")],
      group_by=["journey", "status"], sort=_asc("journey", "status")),
    L("joiners_screen", "Joiners", "Selected candidates and their pre-boarding on the joiners screen.",
      "onboarding", "/joiners"),

    # ───────────────────────────── documents
    T("documents_expiring_next_30_days", "Documents expiring in the next 30 days", "Current documents whose expiry "
      "is within 30 days.", "documents", "documents",
      fields=PERSON + ["kind", "number", "expiry_date", "days_to_expiry"],
      filters=[_is("current"), _rel("expiry_date", "next_30_days")], sort=_asc("expiry_date")),
    T("documents_expired", "Expired documents", "Current documents already expired.", "documents", "documents",
      fields=PERSON + ["kind", "number", "expiry_date", "days_to_expiry"], filters=[_is("current"), _is("expired")],
      sort=_asc("expiry_date")),
    T("work_permits_expiring", "Work permits and visas expiring", "Visas, residence IDs, work permits and labour "
      "cards expiring in the next 30 days.", "documents", "documents",
      fields=PERSON + ["entity", "kind", "expiry_date", "days_to_expiry"],
      filters=[_is("current"), _is("work_permit"), _rel("expiry_date", "next_30_days")], sort=_asc("expiry_date")),
    T("documents_pending_verification", "Documents waiting for a check", "Documents uploaded and not verified yet.",
      "documents", "documents", fields=PERSON + ["kind", "added_by", "added_on"], filters=[_in("status", "pending")],
      sort=_asc("added_on")),
    T("documents_by_kind", "Documents by kind", "Current documents counted by kind and status.", "documents",
      "documents", filters=[_is("current")], group_by=["kind", "status"], sort=_asc("kind", "status")),
    T("documents_without_file", "Documents without a file", "Current documents with no scan attached.",
      "documents", "documents", fields=PERSON + ["kind", "expiry_date"],
      filters=[_is("current"), _is("has_file", False)], sort=_asc("employee_name")),
    L("documents_check", "Documents check", "Missing and expiring documents on the documents check screen.",
      "documents", "/documents/check"),
]

LIBRARY_BY_KEY = {x["key"]: x for x in LIBRARY}
