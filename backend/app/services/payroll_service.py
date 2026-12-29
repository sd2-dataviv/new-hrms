import calendar
from datetime import date, timedelta

from sqlalchemy import extract
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.payroll import PayrollRecord
from app.services import attendance_status, location_service, office_mode
from app.services.shift_service import Policy, ShiftResolver

PF_RATE = 0.12          # 12% employee  +  12% employer
ESI_RATE = 0.0075       # 0.75% employee contribution
ESI_WAGE_LIMIT = 21_000 # monthly gross <= ₹21,000 → ESI applicable


def worked_minutes_of(row: AttendanceLog) -> int:
    """Minutes worked that day, by the same rule as the attendance flags
    (attendance_punch.attendance_flags): the desktop agent's active minutes
    when it reported any, else the punches (in/out pairs minus breaks), else
    check-out minus check-in. A day with no check-out counts 0."""
    if row.active_minutes:
        return row.active_minutes
    if row.worked_minutes is not None:
        return row.worked_minutes
    if row.login_time and row.logout_time:
        return max(0, int((row.logout_time - row.login_time).total_seconds() // 60))
    return 0


# What one day is worth, by its status (attendance_status.resolve)
FULL_PAY = ("present", "late", "holiday", "weekend", attendance_status.WFH, *attendance_status.LEAVE_STATUS.values(),
            attendance_status.BEFORE_GO_LIVE, attendance_status.NO_PUNCH)


def shift_hours(policy: Policy, day) -> float:
    """The shift's length that day, in hours (start to end, night shifts too)."""
    hours = (policy.ends_at(day) - policy.at(day, policy.start)).total_seconds() / 3600
    return hours if hours > 0 else 8.0


def esi_period_months(year: int, month: int) -> list[tuple[int, int]]:
    """45 B: the (year, month)s of this ESI contribution period before this month (April-September,
    October-March)."""
    if 4 <= month <= 9:
        return [(year, m) for m in range(4, month)]
    start_year = year if month >= 10 else year - 1
    out, y, m = [], start_year, 10
    while (y, m) != (year, month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def esi_covered_earlier(db: Session, employee_id: int, year: int, month: int) -> bool:
    """Paid ESI on a regular payslip earlier in this contribution period: covered to its end."""
    from sqlalchemy import and_, or_
    months = esi_period_months(year, month)
    if not months:
        return False
    return db.query(PayrollRecord.id).filter(
        PayrollRecord.employee_id == employee_id, PayrollRecord.run_kind == "regular", PayrollRecord.esi > 0,
        or_(*[and_(PayrollRecord.year == y, PayrollRecord.month == m) for y, m in months])).first() is not None


def day_value(st: attendance_status.DayStatus, policy: Policy, day, fixed: bool = False) -> tuple[float, float]:
    """(paid fraction of the day, of which lost to lateness) for one day.

      present / weekly off / holiday / paid leave   1
      late                                          1 - LATE_DEDUCTION_HOURS / shift hours
      half day (worked under the half-day limit)    0.5
      half-day leave                                0.5 for the leave (unpaid: 0) + 0.5 if the
                                                    other half was worked (late: less the cut)
      absent / unpaid leave / not yet               0
      38 B: a leave day of a type that pays a share (half pay, tiers): that share
      45 E: before go-live 1; fixed salary (`fixed`): no punch / late / half day 1 (no cut)
    """
    if fixed and st.status in ("late", "half_day") and not st.half_leave:
        return 1.0, 0.0
    late_cut = min(1.0, max(0.0, settings.LATE_DEDUCTION_HOURS) / shift_hours(policy, day))
    if st.half_leave:
        leave_part = 0.5 * attendance_status.pay_share(st)
        if st.status in ("present", "late"):
            cut = min(0.5, late_cut) if st.status == "late" else 0.0
            return leave_part + 0.5 - cut, cut
        return leave_part, 0.0
    if st.status == "late":
        return 1.0 - late_cut, late_cut
    if st.status == "half_day":
        return 0.5, 0.0
    share = getattr(st.leave, "share", None)
    if share is not None and st.status == st.leave:
        return float(share), 0.0
    if st.status in FULL_PAY:
        return 1.0, 0.0
    if st.status == attendance_status.NEEDS_CHECK:      # 47 A: the company's needs_check_pay
        return (1.0 if st.paid else 0.0), 0.0
    return 0.0, 0.0             # absent, unpaid_leave, upcoming, not_checked_in


PAY_BASES = ("monthly", "daily", "hourly", "piece", "stipend", "unpaid")   # piece: 7 D; stipend / unpaid: internships


def calculate(db: Session, employee: Employee, month: int, year: int,
              bonus: float = 0.0, deductions: float = 0.0) -> tuple[dict, list[str]]:
    """One employee-month's pay, not stored: (PayrollRecord fields, warnings).

    pay_basis "monthly": salary x paid days / days in the month (below).
    Contract staff (Phase 5): "daily" = pay_rate x days worked (a half day
    counts half, the late cut as for everyone), "hourly" = pay_rate x hours
    worked; no HRA. Agency staff (agency_id set) get a contractor statement:
    no PF, ESI or TDS (the agency handles those)."""
    employee_id = employee.id
    from app.services import org_scope as _scope
    from app.services.gulf_payroll import money_dp
    _ent = _scope.entity_of(db, employee)
    dp = money_dp(_ent.currency if _ent else "INR")   # Phase 6 D: 3 decimals for KWD / OMR / BHD
    from app.services import job_changes as _jobs, pay_revision as _revision
    rev_bonus, rev_bonus_ids = _revision.bonus_for(db, employee_id, year, month)   # Phase 15 D: a cycle's one-time bonus
    if rev_bonus:
        bonus = round(float(bonus or 0) + rev_bonus, dp)
    from app.services import monthly_inputs as _mi                # 26 G: the month's stored inputs
    in_bonus, input_list, day_adj = _mi.payroll_inputs(db, employee_id, year, month)
    if in_bonus:
        bonus = round(float(bonus or 0) + in_bonus, dp)
    inputs_total = round(sum(i["amount"] for i in input_list), dp)

    att_rows = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id == employee_id,
            extract("month", AttendanceLog.date) == month,
            extract("year", AttendanceLog.date) == year,
            AttendanceLog.is_weekend == False,
        )
        .all()
    )

    # Worked time from whatever recorded the day: the desktop agent, phone /
    # kiosk punches, or CCTV check-in and check-out. Before, only the desktop
    # agent counted, so staff who only punched could not be paid at all.
    active_minutes   = sum(worked_minutes_of(r) for r in att_rows)
    overtime_minutes = sum(r.overtime_minutes or 0 for r in att_rows)
    no_checkout      = sorted(r.date for r in att_rows if r.login_time and not r.logout_time
                              and not r.active_minutes and r.worked_minutes is None)

    active_hours     = active_minutes / 60
    expected_hours   = float(settings.EXPECTED_MONTHLY_HOURS)
    shifts           = ShiftResolver(db)

    # Pay by day: every calendar day of the month is worth its status (day_value);
    # basic = salary x paid days / days in the month. Weekly offs, holidays and
    # paid leave are paid; absence and unpaid leave are not; a late day loses
    # LATE_DEDUCTION_HOURS of that day's pay, except the month's first
    # LATE_ALLOWED_PER_MONTH late days (company policy). Days not reached yet are not
    # paid. Phase 11 D: nothing before the joining day is paid, weekly offs and
    # holidays included, so the first month is pro rata. A blank joining date
    # (people from before 11 D whose date was only the record's creation time) pays
    # the whole month as before.
    first, last   = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    # Phase 15 D: the pay in force on each day (applied job changes). None: the record's pay all month,
    # computed exactly as before; a change within the month pays old pay before its date, new pay from it.
    pay_days      = _jobs.pay_in_month(db, employee, first, last)
    by_day        = {} if pay_days is not None and pay_days["varies"] else None
    from app.services.india_compliance import to_date as _to_date
    joined        = _to_date(employee.join_date)
    before_join   = []
    from app.services import internship as _internship      # an ended internship: nothing after its last day
    left_on       = _internship.last_paid_day(db, employee)
    lwd           = _to_date(getattr(employee, "last_working_day", None))     # Phase 13: an exit's last day
    left_why      = "The internship ended"
    if lwd and (not left_on or lwd < left_on):
        left_on, left_why = lwd, "The last working day was"
    after_end     = []
    days_in_month = (last - first).days + 1
    statuses      = attendance_status.statuses_for_range(db, employee, first, last)
    pay_mode, go_live = office_mode.for_employee(db, employee)
    fixed         = pay_mode == "fixed"         # 45 E: a missed punch is paid, no late / half-day cut
    loc           = location_service.location_for(db, employee)
    today         = location_service.now_in(loc.timezone if loc else location_service.FALLBACK_TIMEZONE).date()
    paid_days = late_lost = 0.0
    worked_days = 0.0                   # daily pay: days actually worked (no paid leave / offs)
    late_days = 0
    unpaid_days = 0.0
    not_yet = []
    for d, (st, log) in statuses.items():
        if joined and d < joined:                                       # Phase 11 D: not employed yet
            before_join.append(d)
            continue
        if left_on and d > left_on:                                     # internships: after the last day
            after_end.append(d)
            continue
        if d > today or st.status in ("upcoming", "not_checked_in"):   # weekly offs ahead too
            not_yet.append(d)
            continue
        value, lost = day_value(st, shifts.policy(employee_id, d), d, fixed=fixed)
        if lost:
            late_days += 1
            if late_days <= settings.LATE_ALLOWED_PER_MONTH:   # the month's allowed late days: no cut
                value, lost = value + lost, 0.0
        paid_days += value
        late_lost += lost
        worked_before = worked_days
        if st.half_leave and st.status in ("present", "late"):
            worked_days += 0.5 - min(0.5, lost) if lost else 0.5
        elif st.status in attendance_status.PUNCH_STATUSES or st.status == attendance_status.WFH:
            worked_days += value                                        # a work-from-home day is worked
        unpaid_days += max(0.0, 1.0 - value - lost)
        if by_day is not None:                                          # Phase 15 D: priced at that day's pay
            by_day[d] = (value, lost, worked_days - worked_before)
    if not fixed and not any(st.status in attendance_status.PUNCH_STATUSES or st.leave
                             or st.status == attendance_status.BEFORE_GO_LIVE for st, _ in statuses.values()):  # wfh: a leave mark
        raise ValueError(
            f"No attendance data found for employee {employee_id} in {month}/{year}: "
            "no check-in (desktop agent, punches, kiosk, CCTV or HR) and no approved leave. "
            "Please log attendance before computing payroll."
        )
    pe            = employee                     # Phase 15 D: the employee with this month's pay (the last day's)
    if pay_days is not None:
        pe = _jobs.PayView(employee, *pay_days["last"])
    basis         = pe.pay_basis if pe.pay_basis in PAY_BASES else "monthly"
    rate          = float(pe.pay_rate or 0)
    contractor    = employee.agency_id is not None
    # Roadmap 26 D: on a salary structure, monthly_salary is the gross and the template splits it into lines
    from app.services import salary_structure as _ss
    struct = None
    if basis == "monthly":
        _asg = _ss.assignment_for(db, employee_id, year, month)
        if _asg is not None and _asg.structure is not None and _ss.applies_to(db, pe) is None:
            struct = _asg
    _full_cache: dict = {}

    def _full(salary: float):
        """A full month's breakup at this monthly gross."""
        if salary not in _full_cache:
            _full_cache[salary] = _ss.compute(struct.structure.components or [], salary,
                                              _ss.ctx_for(db, employee, last), struct.overrides or {})
        return _full_cache[salary]
    # 26 G: the month's paid-days correction (attendance itself is not changed), within 0 .. the days employed
    adj_days, adj_note = 0.0, None
    if day_adj is not None:
        if basis in _mi.NO_DAYS_BASES:
            adj_note = f"Paid-days change ({day_adj[0]:+g}) not used: {basis} pay is not paid by days."
        else:
            cap = days_in_month - len(before_join) - len(after_end)
            base = worked_days if basis == "daily" else paid_days
            new = min(max(base + day_adj[0], 0.0), float(cap))
            adj_days = round(new - base, 4)
            if basis == "daily":
                worked_days = new
            else:
                paid_days = new
            if by_day is not None and adj_days:
                v_, lo_, w_ = by_day.get(last, (0.0, 0.0, 0.0))
                by_day[last] = (v_ + adj_days, lo_, w_ + adj_days)
            unpaid_days = max(0.0, unpaid_days - adj_days)
            adj_note = f"Paid days adjusted {adj_days:+g}: {day_adj[1]}" + (
                f" (asked {day_adj[0]:+g}, kept within the month)" if abs(adj_days - day_adj[0]) > 1e-9 else "")
    if basis == "daily":
        per_day       = rate
        basic_salary  = round(rate * worked_days, dp)
        paid_days     = round(worked_days, 4)
        hra           = 0.0
    elif basis == "piece":                               # Phase 7 D: paid for the good pieces (below)
        per_day       = 0.0
        basic_salary  = 0.0
        paid_days     = round(worked_days, 4)
        late_lost     = 0.0
        hra           = 0.0
    elif basis == "hourly":
        per_day       = 0.0                              # paid by the hour: lateness is hours not worked
        basic_salary  = round(rate * active_hours, dp)
        paid_days     = round(worked_days, 4)
        late_lost     = 0.0
        hra           = 0.0
    elif basis == "stipend":                             # interns / apprentices: the month's stipend by days, no HRA
        per_day       = float(pe.monthly_salary or 0) / days_in_month
        basic_salary  = round(per_day * paid_days, dp)
        paid_days     = round(paid_days, 4)
        hra           = 0.0
    else:
        per_day       = pe.monthly_salary / days_in_month
        basic_salary  = round(per_day * paid_days, dp)
        paid_days     = round(paid_days, 4)
        hra           = round(basic_salary * 0.40, dp)
    late_deduction = round(per_day * late_lost, dp)
    salary_on = rate_on = None
    if by_day is not None:                       # Phase 15 D: the pay changed within the month, priced by day
        salary_on = {d: v[1] for d, v in pay_days["days"].items()}
        rate_on = {d: v[2] for d, v in pay_days["days"].items()}
        if basis in ("monthly", "stipend"):
            basic_salary = round(sum(v * salary_on[d] for d, (v, _, _) in by_day.items()) / days_in_month, dp)
            late_deduction = round(sum(lo * salary_on[d] for d, (_, lo, _) in by_day.items()) / days_in_month, dp)
            hra = round(basic_salary * 0.40, dp) if basis == "monthly" else 0.0
        elif basis == "daily":
            basic_salary = round(sum(w * rate_on[d] for d, (_, _, w) in by_day.items()), dp)
            late_deduction = round(sum(lo * rate_on[d] for d, (_, lo, _) in by_day.items()), dp)
        elif basis == "hourly":
            basic_salary = round(sum(worked_minutes_of(r) / 60 * rate_on.get(r.date, rate) for r in att_rows), dp)

    # Roadmap 26 D: each line of the structure paid by day (like basic), at the pay in force that day
    struct_lines: dict[str, float] = {}
    earning_list: list[dict] = []
    struct_comps = (struct.structure.components or []) if struct is not None else []

    def _earned(code: str, line_by_day: bool) -> float:
        if by_day is not None:
            if not line_by_day:
                return _full(salary_on[last]).amount(code) if paid_days > 0 else 0.0
            return sum(v * _full(salary_on[d]).amount(code) for d, (v, _, _) in by_day.items()) / days_in_month
        full = _full(float(pe.monthly_salary or 0)).amount(code)
        if not line_by_day:
            return full if paid_days > 0 else 0.0
        return full * paid_days / days_in_month
    if struct is not None:
        for c in struct_comps:
            if c["kind"] == "earning":
                struct_lines[c["code"]] = round(_earned(c["code"], c.get("by_day", True)), dp)
        basic_salary = struct_lines.get("basic", 0.0)
        hra = struct_lines.get("hra", 0.0)
        earning_list = [{"code": c["code"], "label": c["label"], "amount": struct_lines[c["code"]], "wage": c["wage"],
                         "pf": c["pf"], "esi": c["esi"]}
                        for c in struct_comps if c["kind"] == "earning" and c["code"] not in ("basic", "hra")
                        and struct_lines.get(c["code"])]
    items_total = round(sum(i["amount"] for i in earning_list), dp)

    # Overtime pay: each day's overtime minutes (beyond that day's shift
    # threshold) at that shift's multiplier, the holiday one on a holiday.
    # The hourly rate: the salary over the expected hours (monthly), the rate
    # itself (hourly), or the day rate over that day's shift hours (daily).
    def _hourly(row: AttendanceLog) -> float:
        r_ = rate_on.get(row.date, rate) if rate_on else rate
        if basis == "hourly":
            return r_
        if basis == "daily":
            return r_ / shift_hours(shifts.policy(employee_id, row.date), row.date)
        s = salary_on.get(row.date, pe.monthly_salary) if salary_on else pe.monthly_salary
        if struct is not None:                     # 26 D: the ordinary rate is on wages (Basic + DA), not the gross
            s = _full(float(s or 0)).wages
        return s / expected_hours

    from app.services import india_compliance, org_scope
    entity  = org_scope.entity_of(db, employee)
    indian  = india_compliance.is_indian(entity)
    rules   = india_compliance.rules_of(entity)
    factory = india_compliance.factory_for(db, employee, entity)
    currency = entity.currency if entity else "INR"

    def _holiday(row: AttendanceLog) -> bool:
        st = statuses.get(row.date)                       # a holiday added after the punches counts too
        return bool(row.is_holiday) or (st is not None and st[0].status == "holiday")

    def _multiplier(row: AttendanceLog) -> float:
        p = shifts.policy(employee_id, row.date)
        m = p.holiday_ot_multiplier if _holiday(row) else p.overtime_multiplier
        # Factories Act: overtime at least twice the ordinary rate
        return max(m, float(rules["ot_multiplier_min"])) if factory else m

    # Factory with approval before overtime: a day's overtime is paid up to the
    # hours approved for that day; the rest is reported and not paid.
    approved = (india_compliance.approved_ot_hours(db, employee_id, first, last)
                if factory and rules.get("ot_requires_approval") else None)
    unapproved = {}

    def _paid_ot_minutes(row: AttendanceLog) -> int:
        worked_ot = row.overtime_minutes or 0
        if approved is None:
            return worked_ot
        ok = min(worked_ot, int(round(approved.get(row.date, 0.0) * 60)))
        if worked_ot > ok:
            unapproved[row.date] = worked_ot - ok
        return ok

    paid_ot = {r.id: _paid_ot_minutes(r) for r in att_rows}
    overtime_pay  = round(sum(paid_ot[r.id] / 60 * _hourly(r) * _multiplier(r) for r in att_rows), dp)
    paid_ot_hours = sum(paid_ot.values()) / 60

    # Phase 6 C: UAE and Saudi Arabia. Allowances by day, no HRA, the country's
    # overtime (the rest day and holidays pay every hour worked), social insurance.
    from app.services import gulf_payroll
    gulf = gulf_payroll.is_gulf(entity)
    from app.services import jamaica_payroll                # §79: Jamaica (monthly pay is the whole pay, no HRA)
    jm = jamaica_payroll.is_jamaica(entity)
    if jm:
        hra = 0.0
    allowance_list, allowances_total, air_ticket = [], 0.0, None
    social_employee = social_employer = 0.0
    social_list = []
    gulf_warnings = []
    tax_warnings = []                                    # Phase 14 E-0
    pt_warnings = []                                     # 28 J
    if gulf:
        monthly_allow = gulf_payroll.allowances_on(db, employee_id, last)
        share = (paid_days / days_in_month) if days_in_month else 0.0
        allowance_list = gulf_payroll.allowance_items(monthly_allow, share, dp)
        allowances_total = round(sum(a["amount"] for a in allowance_list), dp)
        air_ticket = round(monthly_allow.get("air_ticket", 0.0) / 12, dp) or None
        hra = 0.0
        basic_h, wage_h = gulf_payroll.hourly_rates(pe, monthly_allow, rules)
        rest_rows = (db.query(AttendanceLog)
                     .filter(AttendanceLog.employee_id == employee_id, AttendanceLog.date >= first,
                             AttendanceLog.date <= last, AttendanceLog.is_weekend == True).all())  # noqa: E712
        overtime_pay, paid_ot_hours, over_cap = 0.0, 0.0, []
        for r in [*att_rows, *rest_rows]:
            rest = bool(r.is_weekend) or _holiday(r)
            pay_r, hours_r = gulf_payroll.overtime_pay(r.overtime_minutes or 0, rest, worked_minutes_of(r),
                                                       r.logout_time, basic_h, wage_h, rules)
            overtime_pay += pay_r
            paid_ot_hours += hours_r
            cap = float(rules.get("ot_max_daily_hours") or 0)
            if cap and not rest and (r.overtime_minutes or 0) / 60 > cap + 1e-9:
                over_cap.append(f"{r.date:%d %b} ({(r.overtime_minutes or 0) / 60:.1f} h)")
        overtime_pay = round(overtime_pay, dp)
        if over_cap:
            gulf_warnings.append(f"Overtime over {float(rules['ot_max_daily_hours']):g} h a day (the legal limit): "
                                 + ", ".join(over_cap) + ".")
        year_cap = float(rules.get("ot_max_yearly_hours") or 0)
        if year_cap:
            ytd = sum((r.overtime_minutes or 0) for r in db.query(AttendanceLog).filter(
                AttendanceLog.employee_id == employee_id, AttendanceLog.date >= date(year, 1, 1),
                AttendanceLog.date <= last)) / 60
            if ytd > year_cap:
                gulf_warnings.append(f"Overtime this year {ytd:.0f} h, over the {year_cap:g} h a year limit.")

    # Phase 7 D: piece-rate pay, or the production incentive above the day's target
    from app.services import shopfloor
    production, production_list = shopfloor.production_pay(db, employee, year, month)
    if basis == "stipend":                               # a stipend has no overtime or production pay
        overtime_pay, production, production_list = 0.0, 0.0, []
    production_warnings = []
    from app.services import incentives as _inc          # Phase 7: the above-target incentive only from approved runs
    if basis != "piece" and production and _inc.production_switched(db, year, month):
        if not _inc.production_run_approved(db, employee_id, year, month):
            production_warnings.append(f"Production above target ({production:,.2f}) is paid only from an approved "
                                       "Production Incentive run (Payroll → Incentives).")
        production, production_list = 0.0, []
    # Phase 15 D: salary arrears of a pay change dated in months already paid (taxable, in gross)
    arrears, arrears_basic, arrears_list, arrears_ids = _jobs.arrears_for(db, employee_id, year, month)
    gross_salary  = round(basic_salary + hra + items_total + allowances_total + bonus + overtime_pay + production
                          + arrears + inputs_total, dp)

    professional_tax = lwf_employee = lwf_employer = 0.0
    employer_esi = 0.0
    pf_basic = esi_base = None
    if contractor or not indian:   # agency staff: the agency pays them; outside India: not Indian PF / ESI / TDS
        employee_pf = employer_pf = esi = tds = 0.0
    else:
        # Phase 9: PF on the basic up to the EPF wage ceiling, unless the company pays on the whole basic
        ceiling = float(rules.get("pf_wage_ceiling") or 0)
        pf_basic = basic_salary + arrears_basic                 # Phase 15 D: arrears of basic are PF wages
        if struct is not None:                                  # 26 D: the lines marked PF wages (Basic, DA, ...)
            pf_basic = sum(struct_lines.get(c["code"], 0.0) for c in struct_comps
                           if c["kind"] == "earning" and c["pf"]) + arrears_basic
        pf_wage = pf_basic if not ceiling else india_compliance.capped_wage(rules, pf_basic, year, month)
        employee_pf = round(pf_wage * PF_RATE, 2)
        employer_pf = round(pf_wage * PF_RATE, 2)
        esi_base = gross_salary
        if struct is not None:                                  # 26 D: less the lines not in ESI wages
            esi_base = round(gross_salary - sum(struct_lines.get(c["code"], 0.0) for c in struct_comps
                                                if c["kind"] == "earning" and not c["esi"]), dp)
        # 45 B: coverage follows the contracted month's ESI wages (not this month's earned pay, cut by
        # LOP or a part month), and someone covered earlier in the contribution period stays covered
        esi_limit = float(rules.get("esi_wage_limit") or ESI_WAGE_LIMIT)
        esi_full = esi_base
        if basis in ("monthly", "stipend"):
            esi_full = (_full(float(pe.monthly_salary or 0)).esi_wages if struct is not None
                        else float(pe.monthly_salary or 0))
        esi_ok = esi_base > 0 and (esi_full <= esi_limit or esi_covered_earlier(db, employee_id, year, month))
        esi          = round(esi_base * ESI_RATE, 2) if esi_ok else 0.0
        employer_esi = round(esi_base * _ss.ESI_EMPLOYER, 2) if esi_ok else 0.0
        # Phase 6 B: the state's Professional Tax and Labour Welfare Fund (site's state)
        state = india_compliance.state_of(db, employee)
        professional_tax, pt_exempt = india_compliance.pt_detail(db, state, gross_salary, month, last, employee,
                                                                 bool(rules.get("pt_half_yearly_spread")))
        lwf_employee, lwf_employer = india_compliance.lwf(db, state, month, last, gross_salary)   # 28 J: tiers / %
        if pt_exempt:
            pt_warnings.append(f"Professional tax: exempt ({pt_exempt})")
        if basis == "stipend":   # internships: each rule per company (an advisor confirms); default PF / ESI off
            if not rules.get("stipend_pf", False):
                employee_pf = employer_pf = 0.0
            if not rules.get("stipend_esi", False):
                esi = 0.0
            if not rules.get("stipend_pt", True):
                professional_tax = lwf_employee = lwf_employer = 0.0
        # Phase 14 E-0: annualised TDS by the financial year's slabs (87A rebate, cess), not this month x 12;
        # Phase 14 E: with the person's regime, declarations (old regime) and previous employer
        from app.services import income_tax, tax_declarations
        full_month = (float(pe.monthly_salary or 0) * (1.4 if basis == "monthly" else 1.0) + allowances_total
                      if basis in ("monthly", "stipend") else gross_salary)
        hra_basic = basic_salary
        if struct is not None:                                  # 26 D: the structure's real month, not x 1.4
            full_month = _full(float(pe.monthly_salary or 0)).gross
            hra_basic = sum(struct_lines.get(c["code"], 0.0) for c in struct_comps if c["kind"] == "earning" and c["wage"])
        tx = tax_declarations.tds_inputs(db, employee, year, month,
                                         current={"basic": hra_basic, "hra": hra, "pf": employee_pf,
                                                  "pt": professional_tax})
        tds, tax_info = income_tax.monthly_tds(db, employee, year, month, gross_salary, full_month,
                                               regime=tx["regime"], other_income=tx["other_income"],
                                               deductions=tx["deductions"], prior_tds=tx["prior_tds"])
        # (a year whose slabs are not confirmed yet is shown once, on the income tax settings, not per payslip)
        if basis == "stipend" and not rules.get("stipend_tds", True):
            tds = 0.0
        if gross_salary <= 0:                     # 37 A6: nothing earned, nothing to deduct from
            professional_tax = lwf_employee = lwf_employer = tds = 0.0
    if gulf and not contractor:
        contract = gulf_payroll.allowances_on(db, employee_id, last)
        social_employee, social_employer, social_list = gulf_payroll.social_insurance(
            pe, rules, gulf_payroll.basic_monthly(pe), contract.get("housing", 0.0),
            country=entity.country, years=gulf_payroll.service_years(india_compliance.to_date(employee.join_date), last),
            dp=dp, day=last)
    if jm and not contractor:                             # §79: NIS, NHT, Education Tax, PAYE, HEART, pension
        social_employee, social_employer, social_list = jamaica_payroll.statutory(
            rules, gross_salary, last, pension=jamaica_payroll.pension_member(rules, employee), dp=dp)

    # Unpaid leave and absence already earn nothing above (day_value), so
    # there is no separate loss-of-pay deduction any more (it was salary / 26
    # per LOP day, taken off a basic that already paid for hours only).
    lop_days_count = round(unpaid_days, 2)
    leave_deduction = 0.0

    # Fines, canteen, uniform, ... for the month, HR's amount at compute and loan
    # instalments; in India within the Payment of Wages Act limits.
    statutory = employee_pf + esi + tds + professional_tax + lwf_employee + social_employee
    canteen, meals = shopfloor.canteen_total(db, employee_id, year, month)
    from app.services import benefits as _benefits                     # 28 M: the insurance premium (your share)
    extra = ([{"kind": "canteen", "label": f"Canteen ({meals} meals)", "amount": canteen}] if canteen else []) +         (_benefits.month_items(db, employee_id, year, month) if not contractor else [])
    plan = india_compliance.plan_deductions(db, employee_id, year, month, gross_salary, statutory, deductions,
                                            rules if (indian or gulf) and not contractor else None, currency,
                                            extra=extra or None)
    deductions = plan.total_items

    net_salary = round(gross_salary - statutory - deductions - plan.total_loans - leave_deduction, dp)
    # Phase 14 A: approved expense claims, paid back with the salary (not taxed: outside gross)
    from app.services import expenses
    reimbursement, reimbursement_list, claim_ids = expenses.payroll_items(db, employee_id, year, month)
    net_salary = round(net_salary + reimbursement, dp)
    min_wage = india_compliance.minimum_wage_check(db, pe, last) if indian and basis != "stipend" else None
    if jm and not contractor:                             # §79: the national minimum, dated
        min_wage = jamaica_payroll.minimum_wage_check(rules, basis, rate, pe.monthly_salary, last)

    def _employer_items() -> list[dict]:
        """26 D: the employer's part of the CTC this month (PF / ESI / LWF as worked out above)."""
        actual = {"employer_pf": employer_pf, "employer_esi": employer_esi, "lwf_employer": lwf_employer}
        out = []
        for c in struct_comps:
            if c["kind"] != "employer":
                continue
            amt = actual[c["code"]] if c["code"] in actual else round(_earned(c["code"], c.get("by_day", True)), dp)
            if amt:
                out.append({"code": c["code"], "label": c["label"], "amount": round(float(amt), dp)})
        return out

    fields = dict(
        active_hours=round(active_hours, 2),
        expected_hours=expected_hours,
        basic_salary=basic_salary,
        hra=hra,
        overtime_pay=overtime_pay,
        gross_salary=gross_salary,
        bonus=bonus,
        employee_pf=employee_pf,
        employer_pf=employer_pf,
        esi=esi,
        tds=tds,
        deductions=deductions,
        leave_deduction=leave_deduction,
        lop_days=lop_days_count,
        net_salary=net_salary,
        paid_days=paid_days,
        days_in_month=days_in_month,
        late_days=late_days,
        late_deduction=late_deduction,
        pay_basis=basis,
        pay_rate=rate if basis != "monthly" else None,
        agency_id=employee.agency_id,
        is_contractor=contractor,
        currency=currency,
        professional_tax=professional_tax,
        lwf_employee=lwf_employee,
        lwf_employer=lwf_employer,
        loan_recovery=plan.total_loans,
        deduction_items=plan.items,
        overtime_hours=round(paid_ot_hours, 2),
        allowance_items=allowance_list or None,
        allowances_total=allowances_total if gulf else None,
        social_employee=social_employee if (gulf or jm) else None,
        social_employer=social_employer if (gulf or jm) else None,
        social_items=social_list or None,
        air_ticket_accrual=air_ticket,
        production_pay=production or None,
        production_items=production_list or None,
        reimbursement=reimbursement or None,
        reimbursement_items=reimbursement_list or None,
        arrears=arrears or None,                  # Phase 15 D
        arrears_items=arrears_list or None,
        structure_id=struct.structure_id if struct is not None else None,     # 26 D
        earning_items=earning_list or None,
        employer_items=(_employer_items() if struct is not None
                        else [{"code": i["code"], "label": i["label"], "amount": i["employer"]}   # §79
                              for i in social_list if i.get("employer")] if jm and social_list else None),
        employer_esi=employer_esi or None,
        pf_wages=round(pf_basic, dp) if pf_basic is not None else None,        # 48 B8: without a structure too
        esi_wages=esi_base if struct is not None else None,
        input_items=input_list or None,           # 26 G
        paid_days_adjustment=adj_days or None,
        paid_days_note=adj_note[:200] if adj_note else None,
        unapproved_ot_hours=round(sum(unapproved.values()) / 60, 2) if approved is not None else None,
        min_wage=min_wage.amount if min_wage else None,
        below_min_wage=min_wage.below if min_wage else None,
        _overtime_minutes=overtime_minutes,       # not stored: for the agency summary
        _loan_recoveries=plan.loans,              # not stored here: compute_payroll records them
        _expense_claims=claim_ids,                # not stored here: compute_payroll stamps them
        _arrears_changes=arrears_ids,             # Phase 15 D: not stored here: compute_payroll stamps them
        _revision_bonus=rev_bonus_ids,
    )
    warnings = []
    if before_join:
        warnings.append(f"Joined on {joined:%d %b %Y}: the {len(before_join)} day(s) before are not paid (pro rata).")
    if after_end:
        warnings.append(f"{left_why} {left_on:%d %b %Y}: the {len(after_end)} day(s) after are not paid.")
    if basis == "stipend" and indian and not rules.get("stipend_pf", False):
        warnings.append("Stipend: no PF / ESI (the company's internship rules; an advisor should confirm).")
    if not_yet:
        warnings.append(f"{first:%B %Y} is not over: {len(not_yet)} day(s) from {min(not_yet):%d %b} are not "
                        "counted yet. Compute again after the month ends.")
    if no_checkout:
        days = ", ".join(f"{d:%d %b}" for d in no_checkout)
        warnings.append(f"{len(no_checkout)} day(s) have a check-in but no check-out: {days}. They are paid "
                        "as days present, with 0 hours worked (no overtime). Correct them on Attendance or "
                        "Timesheets, then compute again.")
    if indian and not contractor and tds is not None:
        from app.services import income_tax as _it
        gap = _it.ytd_missing(db, employee, year, month, go_live)
        if gap:
            warnings.append(f"TDS: the old payroll's pay for {date(*gap[0], 1):%b %Y} to {date(*gap[-1], 1):%b %Y} "
                            "is not entered (Bulk Import, Year So Far), so this year's tax is "
                            "worked out on the pay paid here only.")
    if jm and not contractor:                             # §79: the S01 and the P24 need both numbers
        from app.models.compliance import EmployeeStatutory as _ES
        ids = db.query(_ES.trn, _ES.nis_number).filter(_ES.employee_id == employee_id).first()
        missing = [n for n, v in zip(("TRN", "NIS number"), ids or (None, None)) if not (v or "").strip()]
        if missing:
            warnings.append(f"{' and '.join(missing)} not entered (Statutory details): the S01 needs them.")
        if min_wage and min_wage.below:
            warnings.append(f"Pay is below Jamaica's minimum wage ({min_wage.amount:,.2f} on this pay basis).")
    if not indian and not gulf and not jm:
        warnings.append(f"{entity.name} is in {entity.country}: Indian PF, ESI and TDS are not applied. "
                        "That country's payroll rules are not built yet.")
    warnings.extend(gulf_warnings)
    warnings.extend(production_warnings)
    warnings.extend(pt_warnings)
    warnings.extend(tax_warnings)
    warnings.extend(plan.warnings)
    from app.models.compliance import EmployeeStatutory   # Phase 14 F: a new salary account is worth a second look
    changed = (db.query(EmployeeStatutory.bank_changed_at).filter(EmployeeStatutory.employee_id == employee_id).scalar())
    if changed is not None and first <= changed.date() <= last:
        warnings.append(f"Bank account changed on {changed:%d %b %Y} (approved by HR): check it before paying.")
    if net_salary < 0:                           # 37 A6: finalise refuses it
        warnings.append(f"Net pay is negative ({currency} {net_salary:,.2f}): deductions are more than the "
                        "pay. Change the deductions or hold the salary; it can't be finalised like this.")
    if min_wage and min_wage.below and not jm:            # §79: Jamaica words its own above
        paid = pe.monthly_salary if basis == "monthly" else (rate if basis == "daily" else rate * 8)
        if struct is not None:
            paid = _full(float(pe.monthly_salary or 0)).wages
        warnings.append(f"Below the minimum wage: {employee.name} is paid {currency} {paid:,.2f} {min_wage.basis}; "
                        f"the {min_wage.state} minimum for {min_wage.grade.replace('_', '-')} work is "
                        f"{currency} {min_wage.amount:,.2f} {min_wage.basis}. Raise the pay (Employees page).")
    if unapproved:
        days = ", ".join(f"{d:%d %b} ({m // 60} h {m % 60:02d} m)" for d, m in sorted(unapproved.items()))
        warnings.append(f"Overtime not approved before it was worked is not paid (factory rule): {days}. "
                        "Approve it on Compliance → Overtime and compute again, if it was agreed.")
    if factory:
        breaches = india_compliance.factory_breaches(db, employee_id, first, min(last, today), rules)
        if breaches:
            warnings.append("Factories Act limits broken: " + "; ".join(
                f"{b['date']:%d %b} {b['text']}" if b["rule"] in ("daily_hours", "spread_over") else b["text"]
                for b in breaches[:8]) + (f" (+{len(breaches) - 8} more)" if len(breaches) > 8 else "") + ".")
    if basis in ("daily", "hourly", "piece") and rate <= 0:
        warnings.append(f"{employee.name} is paid {basis} but has no {basis} rate set (Employees page).")
    elif basis == "stipend" and not float(pe.monthly_salary or 0):    # a stipend is the monthly amount
        warnings.append(f"{employee.name} is paid a stipend but has no stipend amount set (Employees page).")
    elif basis == "monthly" and struct is None and not float(pe.monthly_salary or 0):
        warnings.append(f"{employee.name} has no monthly salary set (Employees page): this payslip is 0.")
    if by_day is not None:                                       # Phase 15 D
        moved = sorted(d for d in pay_days["days"] if d > first
                       and pay_days["days"][d] != pay_days["days"][d - timedelta(days=1)])
        warnings.append("Pay changed within the month (job changes): " + ", ".join(f"from {d:%d %b}" for d in moved)
                        + ". The days before are paid at the old pay, the days from it at the new.")
        if len({v[0] for v in pay_days["days"].values()}) > 1:
            warnings.append(f"The pay basis changed in {first:%B %Y}: the whole month is paid on the new basis ({basis}).")
    if arrears_list:
        warnings.append(f"Salary arrears {currency} {arrears:,.2f} (a pay change dated in months already paid): "
                        + "; ".join(f"{i['label']} {currency} {i['amount']:,.2f}" for i in arrears_list) + ".")
    if rev_bonus:
        warnings.append(f"One-time bonus from a pay revision: {currency} {rev_bonus:,.2f} (in Bonus).")
    if adj_note:
        warnings.append(adj_note + ".")
    return fields, warnings


def compute_payroll(
    db: Session,
    employee_id: int,
    month: int,
    year: int,
    bonus: float = 0.0,
    deductions: float = 0.0,
    tax: float = 0.0,   # kept for backwards-compat, ignored (TDS is auto)
    computed_by: int | None = None,     # Phase 7: who computed it (none: the automatic run)
) -> PayrollRecord:
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise ValueError(f"Employee {employee_id} not found")
    locked = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.month == month,
                                             PayrollRecord.year == year, PayrollRecord.status == "final",
                                             PayrollRecord.run_kind == "regular").first())   # 26 E: the regular payslip
    if locked is not None:          # Run payroll: a final month is locked until HR reopens it
        from app.services.payroll_run import PayrollLocked
        raise PayrollLocked(locked)
    from app.services import salary_holds                         # 26 F: a month HR skipped is not computed
    skip = salary_holds.skip_for(db, employee_id, year, month)
    if skip is not None:
        raise salary_holds.SkippedMonth(skip)
    settled = salary_holds.settlement_for(db, employee_id, year, month)
    if settled is not None:                                       # the F&F pays this month's salary
        db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.year == year,
                                       PayrollRecord.month == month, PayrollRecord.run_kind == "regular",
                                       PayrollRecord.status == "draft").delete(synchronize_session=False)
        db.commit()                                               # an earlier draft goes (the run rolls back after)
        from app.services import exit_extras                      # §78 C: the run's text is read by every payroll HR
        raise salary_holds.SettledMonth(settled, settled.id in exit_extras.hidden_settlements(db, None))
    fields, warnings = calculate(db, employee, month, year, bonus, deductions)
    recoveries = fields.get("_loan_recoveries") or []
    claim_ids = fields.get("_expense_claims") or []
    arrears_ids = fields.get("_arrears_changes") or []
    bonus_ids = fields.get("_revision_bonus") or []
    fields = {k: v for k, v in fields.items() if not k.startswith("_")}
    from app.services import india_compliance
    india_compliance.save_loan_recoveries(db, employee_id, year, month, recoveries)
    from app.services import expenses
    expenses.stamp(db, employee_id, year, month, claim_ids)
    from app.services import job_changes, pay_revision           # Phase 15 D: arrears and bonuses paid once
    job_changes.stamp_arrears(db, employee_id, year, month, arrears_ids)
    pay_revision.stamp_bonus(db, employee_id, year, month, bonus_ids)
    existing = (
        db.query(PayrollRecord)
        .filter(
            PayrollRecord.employee_id == employee_id,
            PayrollRecord.month == month,
            PayrollRecord.year == year,
            PayrollRecord.run_kind == "regular",
        )
        .first()
    )

    if existing:
        for k, v in fields.items():
            setattr(existing, k, v)
        record = existing
    else:
        record = PayrollRecord(employee_id=employee_id, month=month, year=year, status="draft", **fields)
        db.add(record)
    from app.services import payroll_checks
    payroll_checks.ensure(db, employee)                          # Phase 5: made after the new-hire check was turned on
    record.payment_status = salary_holds.payment_status_for(db, employee_id, year, month, record.payment_status)
    record.computed_by, record.sent_by, record.sent_at = computed_by, None, None   # Phase 7: send it again
    from app.services import attendance_arrears                  # 59 B: it pays its own attendance now
    attendance_arrears.drop_open(db, employee_id, year, month)
    if record.payment_status == "held":
        warnings.append(f"{payroll_checks.WAITING} (Payroll → New Hires): computed, but left out of the bank and pay "
                        "files." if payroll_checks.blocks_pay(db, employee_id)
                        else "Payment on hold (Payroll → Holds): computed, but left out of the bank and pay files.")
    db.commit()
    db.refresh(record)
    # Not stored: shown with this computation (the router adds its own).
    record.warnings = warnings
    record.late_allowed = settings.LATE_ALLOWED_PER_MONTH
    return record


def full_month_of(db: Session, employee: Employee, year: int, month: int) -> float:
    """26 E: a full month's gross at today's pay (the TDS projection of an off-cycle payment): the structure's
    gross, today's rule (basic x 1.4), the stipend, or a daily / hourly rate as a month."""
    from app.services import salary_structure
    basis = employee.pay_basis or "monthly"
    if basis == "monthly":
        got = salary_structure.breakup_of(db, employee, year, month)
        return got[0].gross if got else float(employee.monthly_salary or 0) * 1.4
    if basis == "stipend":
        return float(employee.monthly_salary or 0)
    if basis == "daily":
        return float(employee.pay_rate or 0) * 26
    if basis == "hourly":
        return float(employee.pay_rate or 0) * 208
    return 0.0
