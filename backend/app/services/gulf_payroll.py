"""
Gulf payroll rules (Phase 6 C: UAE and Saudi Arabia; Phase 6 D: Qatar, Kuwait,
Oman and Bahrain). Every figure comes from the entity's rules (models/org.py
*_RULES, changed on Organisation), to be confirmed with the client's advisor.

  allowances_on / allowance_items   contract allowances, paid by day like the basic
  hourly_rates / overtime_pay       UAE: basic hourly x 1.25 (1.5 at night or on the rest day);
                                    KSA: wage hourly + 50 % of the basic hourly
  social_insurance                  GOSI (Saudi Arabia), GPSSA (UAE nationals), or a table (6 D)
  ramadan_minutes                   how much shorter a Ramadan day is
  ban_window / shift_hits_ban       the summer midday ban for outdoor work
  eosb_uae / eosb_ksa / eosb_tiers  end-of-service benefit (tiers: days a year, 6 D)
  money_dp                          2 decimals, 3 for KWD / OMR / BHD (fils, baisa)
  air_ticket_accrued                the annual ticket's value accrued since the last one
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.models.compliance import ALLOWANCE_LABELS, AirTicketPayout, EmployeeAllowance
from app.models.employee import Employee
from app.models.org import LegalEntity

GULF_PACKS = ("uae", "ksa", "qatar", "kuwait", "oman", "bahrain")
THREE_DECIMALS = ("KWD", "OMR", "BHD")


def is_gulf(entity: LegalEntity | None) -> bool:
    return entity is not None and entity.payroll_pack in GULF_PACKS


def money_dp(currency: str | None) -> int:
    """Decimals a currency is paid in: 3 for the Kuwaiti dinar, Omani rial and Bahraini dinar."""
    return 3 if (currency or "").upper() in THREE_DECIMALS else 2


def is_national(employee: Employee, country: str | None) -> bool:
    return bool(country) and (employee.nationality or "").upper() == country.upper()


def service_years(join: date | None, day: date) -> float:
    return _service_days(join, day) / 365


def _t(v: str) -> time:
    return time.fromisoformat(v)


# ─────────────────────────────────────────────────────────────── allowances

def allowances_on(db: Session, employee_id: int, day: date) -> dict[str, float]:
    """{kind: monthly amount} in force on `day` (the latest from-date wins per kind)."""
    rows = (db.query(EmployeeAllowance)
            .filter(EmployeeAllowance.employee_id == employee_id, EmployeeAllowance.effective_from <= day)
            .order_by(EmployeeAllowance.effective_from, EmployeeAllowance.id).all())
    out: dict[str, float] = {}
    for r in rows:                      # oldest first: a later from-date replaces the kind's amount
        if r.effective_to is not None and r.effective_to < day:
            out.pop(r.kind, None)       # this one ended before the day
            continue
        out[r.kind] = float(r.amount)
    return {k: v for k, v in out.items() if v}


def allowance_items(monthly: dict[str, float], share: float, dp: int = 2) -> list[dict]:
    """The month's allowances, paid by day (share = paid days / days in month); no air ticket."""
    return [{"kind": k, "label": ALLOWANCE_LABELS.get(k, k), "amount": round(v * share, dp)}
            for k, v in sorted(monthly.items()) if k != "air_ticket" and v]


# ─────────────────────────────────────────────────────────────── overtime

def basic_monthly(employee: Employee) -> float:
    basis = employee.pay_basis or "monthly"
    if basis == "monthly":
        return float(employee.monthly_salary or 0)
    return float(employee.pay_rate or 0) * (365 / 12 if basis == "daily" else 0)


def hourly_rates(employee: Employee, monthly_allowances: dict[str, float], rules: dict) -> tuple[float, float]:
    """(basic hourly, wage hourly): monthly x 12 / 365 / standard daily hours; the
    wage includes the fixed allowances (not the air ticket)."""
    std = float(rules.get("standard_daily_hours") or 8)
    if (employee.pay_basis or "monthly") == "hourly":
        basic_h = float(employee.pay_rate or 0)
        extra = sum(v for k, v in monthly_allowances.items() if k != "air_ticket") * 12 / 365 / std
        return basic_h, basic_h + extra
    if (employee.pay_basis or "monthly") == "daily":
        basic_m = float(employee.pay_rate or 0) * 365 / 12
    else:
        basic_m = float(employee.monthly_salary or 0)
    wage_m = basic_m + sum(v for k, v in monthly_allowances.items() if k != "air_ticket")
    return basic_m * 12 / 365 / std, wage_m * 12 / 365 / std


def night_minutes(logout: datetime | None, ot_minutes: int, rules: dict) -> int:
    """Of the overtime at the end of the day (the last ot_minutes before check-out),
    the minutes inside the night window (ot_night_start .. ot_night_end)."""
    if not logout or ot_minutes <= 0:
        return 0
    start, end = _t(rules["ot_night_start"]), _t(rules["ot_night_end"])
    a, b = logout - timedelta(minutes=ot_minutes), logout
    total = 0
    for d in (logout.date() - timedelta(days=1), logout.date()):
        ws = datetime.combine(d, start)
        we = datetime.combine(d + timedelta(days=1) if end <= start else d, end)
        lo, hi = max(a, ws), min(b, we)
        if hi > lo:
            total += int((hi - lo).total_seconds() // 60)
    return min(total, ot_minutes)


def overtime_pay(ot_minutes: int, rest_day: bool, worked_minutes: int, logout: datetime | None,
                 basic_h: float, wage_h: float, rules: dict) -> tuple[float, float]:
    """(pay, hours paid) for one day. A rest day / holiday pays every hour worked."""
    minutes = worked_minutes if rest_day else ot_minutes
    if minutes <= 0:
        return 0.0, 0.0
    hours = minutes / 60
    if rules.get("ot_formula") == "ksa":
        return hours * (wage_h + 0.5 * basic_h), hours
    if rest_day:
        return hours * basic_h * float(rules["ot_rest_day_multiplier"]), hours
    night = night_minutes(logout, ot_minutes, rules)
    return basic_h * ((minutes - night) / 60 * float(rules["ot_multiplier"])
                      + night / 60 * float(rules["ot_night_multiplier"])), hours


# ─────────────────────────────────────────────────────────────── social insurance

def gosi_annuity_percent(employee: Employee, rules: dict, day: date | None) -> tuple[float, float]:
    """(employee %, employer %) of the GOSI annuity: a Saudi who joined on or after
    gosi_new_joiner_since pays the year's rate from gosi_new_annuity_schedule (2024 law)."""
    emp, er = float(rules["gosi_annuity_employee_percent"]), float(rules["gosi_annuity_employer_percent"])
    since, sched = rules.get("gosi_new_joiner_since"), rules.get("gosi_new_annuity_schedule") or []
    join = employee.join_date.date() if isinstance(employee.join_date, datetime) else employee.join_date
    if not (since and day and join and join >= date.fromisoformat(since)):
        return emp, er
    for t in sorted(sched, key=lambda t: t["from"]):
        if date.fromisoformat(t["from"]) <= day:
            emp = er = float(t["percent"])
    return emp, er


def social_insurance(employee: Employee, rules: dict, basic_m: float, housing_m: float,
                     country: str | None = None, years: float | None = None, dp: int = 2,
                     day: date | None = None) -> tuple[float, float, list]:
    """(employee share, employer share, [{"label", "employee", "employer"}]) a month,
    on the contract wage (basic + housing), within the scheme's floor and cap.
    "table" (Phase 6 D): each line of rules["si_items"] that applies to the person
    (nationals / others / all; optionally by years of service)."""
    kind = rules.get("social_insurance")
    nat = (employee.nationality or "").upper()
    items = []
    if kind == "table":
        national = is_national(employee, country)
        for it in rules.get("si_items") or []:
            applies = it.get("applies", "all")
            if (applies == "nationals" and not national) or (applies == "others" and national):
                continue
            y = years or 0.0
            if it.get("from_years") is not None and y < float(it["from_years"]):
                continue
            if it.get("to_years") is not None and y >= float(it["to_years"]):
                continue
            wage = basic_m + (housing_m if it.get("wage", "basic_housing") == "basic_housing" else 0.0)
            wage = max(float(it.get("min") or 0), wage)
            if float(it.get("cap") or 0):
                wage = min(float(it["cap"]), wage)
            items.append({"label": it["label"], "employee": wage * float(it.get("employee_percent") or 0) / 100,
                          "employer": wage * float(it.get("employer_percent") or 0) / 100})
    elif kind == "gosi":
        wage = min(float(rules["gosi_wage_cap"]), max(float(rules["gosi_wage_min"]), basic_m + housing_m))
        if nat == "SA":
            a_emp, a_er = gosi_annuity_percent(employee, rules, day)
            items.append({"label": "GOSI annuities", "employee": wage * a_emp / 100, "employer": wage * a_er / 100})
            items.append({"label": "SANED (unemployment)", "employee": wage * float(rules["gosi_saned_employee_percent"]) / 100,
                          "employer": wage * float(rules["gosi_saned_employer_percent"]) / 100})
        items.append({"label": "GOSI occupational hazards", "employee": 0.0,
                      "employer": wage * float(rules["gosi_hazards_employer_percent"]) / 100})
    elif kind == "gpssa" and nat == "AE":
        wage = min(float(rules["gpssa_wage_cap"]), max(float(rules["gpssa_wage_min"]), basic_m + housing_m))
        er = float(rules["gpssa_employer_percent"])
        if float(rules.get("gpssa_employer_full_above") or 0) and wage >= float(rules["gpssa_employer_full_above"]):
            er += float(rules.get("gpssa_government_percent") or 0)       # the employer pays the government's share
        items.append({"label": "GPSSA pension", "employee": wage * float(rules["gpssa_employee_percent"]) / 100,
                      "employer": wage * er / 100})
    items = [{**i, "employee": round(i["employee"], dp), "employer": round(i["employer"], dp)} for i in items]
    return (round(sum(i["employee"] for i in items), dp), round(sum(i["employer"] for i in items), dp), items)


# ─────────────────────────────────────────────────────────────── Ramadan and the midday ban

def in_ramadan(day: date, rules: dict) -> bool:
    for p in rules.get("ramadan_periods") or []:
        try:
            if date.fromisoformat(p["start"]) <= day <= date.fromisoformat(p["end"]):
                return True
        except (KeyError, ValueError, TypeError):
            continue
    return False


def ramadan_minutes(overtime_after_minutes: int, rules: dict) -> int:
    """How many minutes shorter a Ramadan working day is."""
    if rules.get("ramadan_mode") == "daily_hours":
        return max(0, overtime_after_minutes - int(float(rules["ramadan_daily_hours"]) * 60))
    return int(float(rules.get("ramadan_reduce_hours") or 0) * 60)


def ban_window(rules: dict, day: date) -> tuple[datetime, datetime] | None:
    """The midday ban's hours on `day`, if `day` is in its season (from/to as MM-DD)."""
    ban = rules.get("midday_ban") or {}
    if rules.get("midday_ban_mode", "off") == "off" or not ban:
        return None
    try:
        frm = date(day.year, *map(int, ban["from"].split("-")))
        to = date(day.year, *map(int, ban["to"].split("-")))
        start, end = _t(ban["start"]), _t(ban["end"])
    except (KeyError, ValueError, TypeError):
        return None
    if not frm <= day <= to:
        return None
    return datetime.combine(day, start), datetime.combine(day, end)


def shift_hits_ban(policy, day: date, rules: dict) -> bool:
    """The shift works through the ban hours (its lunch break doesn't cover them)."""
    w = ban_window(rules, day)
    if w is None or policy.is_off(day):
        return False
    ws, we = w
    start, end = policy.at(day, policy.start), policy.ends_at(day)
    if end <= ws or start >= we:
        return False
    lunch_s, lunch_e = policy.at(day, policy.lunch_start), policy.at(day, policy.lunch_end)
    return not (lunch_s <= max(ws, start) and lunch_e >= min(we, end))


def ban_dates(rules: dict, start: date, end: date | None) -> list[date]:
    """Days of start..end (an open end: a year) in the midday ban's season."""
    last = end or start + timedelta(days=365)
    days, d = [], start
    while d <= last and len(days) < 400:
        if ban_window(rules, d) is not None:
            days.append(d)
        d += timedelta(days=1)
    return days


# ─────────────────────────────────────────────────────────────── end of service

def _service_days(join: date | None, last_day: date) -> int:
    return 0 if join is None or last_day < join else (last_day - join).days + 1


def eosb_uae(basic_m: float, join: date | None, last_day: date, rules: dict) -> tuple[float, str]:
    """21 days' basic a year for the first 5 years, 30 days a year after; part
    years pro rata; at least 1 year's service; at most 2 years' basic.
    A day's basic = monthly x 12 / 365."""
    if join is None:
        return 0.0, "No date of joining recorded (Employees page)"
    years = _service_days(join, last_day) / 365
    if years < 1:
        return 0.0, f"Service {years:.2f} years: needs 1 year"
    daily = basic_m * 12 / 365
    amount = min(daily * (21 * min(years, 5) + 30 * max(0.0, years - 5)), basic_m * 24)
    return round(amount, 2), (f"{years:.2f} years: 21 days × {min(years, 5):.2f}"
                              + (f" + 30 days × {years - 5:.2f}" if years > 5 else "") + f" at {daily:,.2f} a day"
                              + (" (capped at 2 years' basic)" if amount >= basic_m * 24 - 0.005 else ""))


def eosb_ksa(wage_m: float, join: date | None, last_day: date, reason: str, rules: dict) -> tuple[float, str]:
    """Half a month's wage a year for the first 5 years, a month a year after.
    On resignation: under 2 years none, 2-5 one third, 5-10 two thirds, 10+ all."""
    if join is None:
        return 0.0, "No date of joining recorded (Employees page)"
    years = _service_days(join, last_day) / 365
    full = wage_m * (0.5 * min(years, 5) + max(0.0, years - 5))
    share, why = 1.0, ""
    if reason == "resignation":
        share = 0 if years < 2 else 1 / 3 if years < 5 else 2 / 3 if years < 10 else 1.0
        why = {0: " (resigned under 2 years: none)", 1 / 3: " (resigned, 2-5 years: one third)",
               2 / 3: " (resigned, 5-10 years: two thirds)"}.get(share, "")
    return round(full * share, 2), (f"{years:.2f} years: ½ month × {min(years, 5):.2f}"
                                    + (f" + 1 month × {years - 5:.2f}" if years > 5 else "")
                                    + f" at {wage_m:,.2f} a month{why}")


def eosb_tiers(wage_m: float, join: date | None, last_day: date, reason: str, rules: dict,
               national: bool = False, dp: int = 2) -> tuple[float, str]:
    """Phase 6 D (Qatar, Kuwait, Oman, Bahrain): days' pay a year by tier
    (rules["eosb_tiers"], a day = wage / eosb_day_divisor), part years pro rata,
    after eosb_min_years, capped at eosb_cap_months, reduced on resignation by
    eosb_resignation; none for nationals when eosb_nationals is off, none from the
    employer when eosb_via_insurance (the insurer pays it)."""
    if national and not rules.get("eosb_nationals", True):
        return 0.0, "A national: covered by the pension (social insurance) instead"
    if rules.get("eosb_via_insurance"):
        return 0.0, "Paid by the social insurer from the employer's monthly contributions (nothing due here)"
    if join is None:
        return 0.0, "No date of joining recorded (Employees page)"
    years = service_years(join, last_day)
    least = float(rules.get("eosb_min_years") or 0)
    if years < least:
        return 0.0, f"Service {years:.2f} years: needs {least:g} year(s)"
    divisor = float(rules.get("eosb_day_divisor") or 30)
    daily = wage_m / divisor
    days, parts, start = 0.0, [], 0.0
    for t in rules.get("eosb_tiers") or []:
        end = t.get("years")
        span = max(0.0, (years if end is None else min(years, float(end))) - start)
        if span > 0:
            days += span * float(t["days"])
            parts.append(f"{float(t['days']):g} days × {span:.2f}")
        if end is None or years <= float(end):
            break
        start = float(end)
    amount = days * daily
    capped = ""
    cap = float(rules.get("eosb_cap_months") or 0)
    if cap and amount > wage_m * cap:
        amount, capped = wage_m * cap, f" (capped at {cap:g} months' wage)"
    why = ""
    if reason == "resignation":
        share = 1.0
        for t in rules.get("eosb_resignation") or []:
            if years < float(t["under_years"]):
                share = float(t["share"])
                break
        if share < 1:
            amount *= share
            why = f" (resigned: {share:.0%})" if share else " (resigned: none)"
    return round(amount, dp), (f"{years:.2f} years: " + (" + ".join(parts) or "0 days")
                               + f" at {daily:,.{dp}f} a day (wage / {divisor:g}){capped}{why}")


def air_ticket_accrued(db: Session, employee_id: int, upto: date) -> tuple[float, str]:
    """The current annual ticket value / 12 for each full month since the last
    ticket given (or since the allowance started)."""
    t = allowances_on(db, employee_id, upto).get("air_ticket")
    if not t:
        return 0.0, ""
    since = (db.query(EmployeeAllowance.effective_from)
             .filter(EmployeeAllowance.employee_id == employee_id, EmployeeAllowance.kind == "air_ticket")
             .order_by(EmployeeAllowance.effective_from).first())[0]
    last = (db.query(AirTicketPayout.date).filter(AirTicketPayout.employee_id == employee_id,
                                                  AirTicketPayout.date <= upto)
            .order_by(AirTicketPayout.date.desc()).first())
    if last and last[0] > since:
        since = last[0]
    end = upto + timedelta(days=1)                       # the last day counts: 1 Jan .. 31 Oct is 10 months
    months = (end.year - since.year) * 12 + (end.month - since.month) - (1 if end.day < since.day else 0)
    months = max(0, months)
    return round(t / 12 * months, 2), f"{months} month(s) × {t:,.2f} / 12 since {since:%d %b %Y}"
