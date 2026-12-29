"""
§79 (Phase 13): Jamaica's payroll and labour rules. Every figure comes from the entity's rules (models/org.py
JAMAICA_RULES, seeded from public sources on 2026-12-29), so HR and the client's adviser can change it.

  is_jamaica(entity)                       the entity runs the Jamaica pack
  statutory(rules, gross, on, pension=)    NIS, NHT, Education Tax, PAYE, HEART and the pension plan for a month:
                                           (employee total, employer total, the payslip's social_items)
  minimum_wage_check(rules, basis, ...)    the national minimum on the payslip's basis, and whether pay is below
  notice_weeks / redundancy(...)           the ETRP Act's notice by service and redundancy pay
  holidays(year, sunday_to_monday)         the ten public holidays (Easter-based ones worked out)
  check_rule(key, value)                   validation of the rules that are lists or words

PAYE is worked out per pay period (a twelfth of the yearly threshold and of the higher-rate start); the NIS
ceiling likewise. Cumulative PAYE is an open question for the adviser (docs/requirements/jamaica-country-pack.md).
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from types import SimpleNamespace

PACK = "jamaica"
STRUCTURED = ("paye_threshold_schedule", "minimum_wage_schedule", "notice_tiers", "redundancy_tiers",
              "pension_name", "pension_from")
PENSION_FROM = ("joining", "confirmation")
CODES = ("pension", "nis", "nht", "edtax", "paye", "heart")
LABELS = {"nis": "NIS", "nht": "NHT", "edtax": "Education Tax", "paye": "PAYE income tax",
          "heart": "HEART/NSTA Trust", "pension": "Pension"}


def is_jamaica(entity) -> bool:
    return entity is not None and getattr(entity, "payroll_pack", None) == PACK


def _f(rules: dict, key: str) -> float:
    try:
        return float(rules.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def _dated(rows, on: date, key: str) -> float | None:
    """The value of the latest row with from <= on (rows: [{"from": "YYYY-MM-DD", key: n}])."""
    best = None
    for r in rows or []:
        try:
            start = date.fromisoformat(str(r["from"]))
        except (KeyError, TypeError, ValueError):
            continue
        if start <= on and (best is None or start >= best[0]):
            best = (start, float(r.get(key) or 0))
    return best[1] if best else None


def threshold_on(rules: dict, on: date) -> float:
    """The yearly PAYE threshold in force on that day (0 when none is set)."""
    return _dated(rules.get("paye_threshold_schedule"), on, "yearly") or 0.0


def minimum_weekly_on(rules: dict, on: date) -> float | None:
    return _dated(rules.get("minimum_wage_schedule"), on, "weekly")


def pension_member(rules: dict, employee) -> bool:
    """The company's pension plan applies: a plan with a rate, and confirmed staff when it starts at confirmation."""
    if not (rules.get("pension_name") and (_f(rules, "pension_employee_percent") or _f(rules, "pension_employer_percent"))):
        return False
    if rules.get("pension_from") == "confirmation":
        return getattr(employee, "employment_status", None) != "probation"
    return True


def _r(x: float, dp: int) -> float:
    return round(x + 0.0, dp)


def statutory(rules: dict, gross: float, on: date, *, pension: bool = False, dp: int = 2):
    """A month's Jamaican lines on gross pay. Returns (employee total, employer total, items), each item
    {"code", "label", "employee", "employer", "wage"} (PAYE adds "threshold": the month's share)."""
    gross = max(0.0, float(gross or 0))
    if gross <= 0:
        return 0.0, 0.0, []
    items = []

    def add(code, employee, employer, wage, label=None, **extra):
        e, r = _r(employee, dp), _r(employer, dp)
        if e or r:
            items.append({"code": code, "label": label or LABELS[code], "employee": e, "employer": r,
                          "wage": _r(wage, dp), **extra})
        return e

    pens_e = pens_r = 0.0
    if pension:
        pens_e = add("pension", gross * _f(rules, "pension_employee_percent") / 100,
                     gross * _f(rules, "pension_employer_percent") / 100, gross,
                     label=str(rules.get("pension_name") or LABELS["pension"]))
    ceiling = _f(rules, "nis_yearly_ceiling") / 12
    nis_wage = min(gross, ceiling) if ceiling else gross
    nis_e = add("nis", nis_wage * _f(rules, "nis_employee_percent") / 100,
                nis_wage * _f(rules, "nis_employer_percent") / 100, nis_wage)
    add("nht", gross * _f(rules, "nht_employee_percent") / 100, gross * _f(rules, "nht_employer_percent") / 100, gross)
    pension_off = min(pens_e, gross * _f(rules, "pension_tax_cap_percent") / 100)
    statutory_income = max(0.0, gross - nis_e - pension_off)
    add("edtax", statutory_income * _f(rules, "edtax_employee_percent") / 100,
        statutory_income * _f(rules, "edtax_employer_percent") / 100, statutory_income)
    threshold = threshold_on(rules, on) / 12
    higher_from = _f(rules, "paye_higher_from_yearly") / 12
    low_top = min(statutory_income, higher_from) if higher_from else statutory_income
    tax = max(0.0, low_top - threshold) * _f(rules, "paye_rate") / 100
    if higher_from:
        tax += max(0.0, statutory_income - max(higher_from, threshold)) * _f(rules, "paye_higher_rate") / 100
    tax = _r(tax, dp)
    if tax or statutory_income:
        items.append({"code": "paye", "label": LABELS["paye"], "employee": tax, "employer": 0.0,
                      "wage": _r(statutory_income, dp), "threshold": _r(threshold, dp)})
    add("heart", 0.0, gross * _f(rules, "heart_employer_percent") / 100, gross)
    if not any(i["employee"] or i["employer"] for i in items):
        return 0.0, 0.0, []
    employee_total = _r(sum(i["employee"] for i in items), dp)
    employer_total = _r(sum(i["employer"] for i in items), dp)
    return employee_total, employer_total, [i for i in items if i["employee"] or i["employer"]]


def item(record, code: str) -> dict:
    """One line of a payslip's social_items by code ({} when absent)."""
    for i in getattr(record, "social_items", None) or []:
        if isinstance(i, dict) and i.get("code") == code:
            return i
    return {}


def minimum_wage_check(rules: dict, basis: str, rate: float | None, monthly: float | None, on: date):
    """The national minimum on the pay's basis (monthly: weekly x 52 / 12; daily: a fifth of the week; hourly: the
    week / its hours), and whether the agreed pay is below it. None for piece-rate, stipends and unpaid."""
    weekly = minimum_weekly_on(rules, on)
    if not weekly or basis not in ("monthly", "daily", "hourly"):
        return None
    hours = _f(rules, "minimum_wage_weekly_hours") or 40.0
    if basis == "monthly":
        amount, pay = weekly * 52 / 12, float(monthly or 0)
    elif basis == "daily":
        amount, pay = weekly / 5, float(rate or 0)
    else:
        amount, pay = weekly / hours, float(rate or 0)
    amount = round(amount, 2)
    return SimpleNamespace(amount=amount, below=pay > 0 and pay + 1e-9 < amount)


def service_years(join: date | None, last: date) -> float:
    if join is None or last < join:
        return 0.0
    return ((last - join).days + 1) / 365.25


def notice_weeks(rules: dict, years: float) -> float:
    """The employer's minimum notice for this service (only after 4 weeks' service)."""
    if years * 52.18 < 4:
        return 0.0
    for t in rules.get("notice_tiers") or []:
        under = t.get("under_years")
        if under is None or years < float(under):
            return float(t.get("weeks") or 0)
    return 0.0


def weekly_wage(monthly: float) -> float:
    return float(monthly or 0) * 12 / 52


def redundancy(rules: dict, weekly: float, join: date | None, last: date, dp: int = 2) -> tuple[float, str]:
    """ETRP Act redundancy pay: none before the minimum service; then the tiers' weeks' pay for each whole year."""
    if join is None:
        return 0.0, "No joining date: enter it to work out redundancy pay"
    weeks_served = ((last - join).days + 1) / 7
    need = _f(rules, "redundancy_min_weeks")
    if weeks_served + 1e-9 < need:
        return 0.0, f"{weeks_served:.0f} weeks of service, less than the {need:g} weeks needed"
    years = int(service_years(join, last) + 1e-9)
    left, done, weeks, parts = years, 0, 0.0, []
    for t in rules.get("redundancy_tiers") or []:
        upto = t.get("years")
        n = left if upto is None else max(0, min(left, int(upto) - done))
        if n:
            w = float(t.get("weeks") or 0)
            weeks += n * w
            parts.append(f"{n} year(s) x {w:g} weeks")
            left -= n
            done += n
        if not left:
            break
    amount = round(weeks * weekly, dp)
    detail = (f"{years} whole year(s): " + " + ".join(parts) + f" = {weeks:g} weeks x {weekly:,.2f} a week"
              if parts else f"{years} whole year(s): nothing due")
    return amount, detail


def easter(year: int) -> date:
    """Easter Sunday (Gregorian, the anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def holidays(year: int, sunday_to_monday: bool = True) -> list[tuple[date, str]]:
    """The ten public holidays. A holiday on a Sunday moves to the Monday (Labour Day on a Saturday too); a day
    already taken moves on to the next free day (Boxing Day after a moved Christmas)."""
    e = easter(year)
    oct1 = date(year, 10, 1)
    heroes = oct1 + timedelta(days=(0 - oct1.weekday()) % 7 + 14)        # the third Monday of October
    base = [(date(year, 1, 1), "New Year's Day"), (e - timedelta(days=46), "Ash Wednesday"),
            (e - timedelta(days=2), "Good Friday"), (e + timedelta(days=1), "Easter Monday"),
            (date(year, 5, 23), "Labour Day"), (date(year, 8, 1), "Emancipation Day"),
            (date(year, 8, 6), "Independence Day"), (heroes, "National Heroes Day"),
            (date(year, 12, 25), "Christmas Day"), (date(year, 12, 26), "Boxing Day")]
    out, taken = [], set()
    for day, name in base:
        moved = day
        if sunday_to_monday and (day.weekday() == 6 or (name == "Labour Day" and day.weekday() == 5)):
            moved = day + timedelta(days=1 if day.weekday() == 6 else 2)
        while moved in taken:
            moved += timedelta(days=1)
        taken.add(moved)
        out.append((moved, name if moved == day else f"{name} (observed)"))
    return sorted(out)


def check_rule(key: str, val):
    """Validation of the Jamaican rules that are words or lists (numbers go through the generic check)."""
    if key == "pension_name":
        val = (val or "").strip()
        if len(val) > 80:
            raise ValueError("pension_name: at most 80 characters")
        return val
    if key == "pension_from":
        if val not in PENSION_FROM:
            raise ValueError(f"pension_from: one of {', '.join(PENSION_FROM)}")
        return val
    if not isinstance(val, list) or len(val) > 40:
        raise ValueError(f"{key}: a list of up to 40 rows")
    out = []
    if key in ("paye_threshold_schedule", "minimum_wage_schedule"):
        field = "yearly" if key == "paye_threshold_schedule" else "weekly"
        for r in val:
            try:
                start = date.fromisoformat(str(r["from"]))
                n = float(r[field])
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"{key}: each row needs from (YYYY-MM-DD) and {field} (a number)")
            if not math.isfinite(n) or n <= 0:
                raise ValueError(f"{key}: {field} more than 0")
            out.append({"from": start.isoformat(), field: n})
        if len({r["from"] for r in out}) != len(out):
            raise ValueError(f"{key}: one row per date")
        return sorted(out, key=lambda r: r["from"])
    limit_key = "under_years" if key == "notice_tiers" else "years"
    for i, r in enumerate(val):
        try:
            weeks = float(r["weeks"])
            limit = r.get(limit_key)
            limit = None if limit is None else float(limit)
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{key}: each row needs weeks and {limit_key} (a number, or none on the last row)")
        if not 0 <= weeks <= 52 or (limit is not None and limit <= 0):
            raise ValueError(f"{key}: weeks 0 to 52, {limit_key} more than 0")
        if (limit is None) != (i == len(val) - 1):
            raise ValueError(f"{key}: only the last row has no {limit_key}")
        out.append({limit_key: limit, "weeks": weeks})
    lims = [r[limit_key] for r in out if r[limit_key] is not None]
    if lims != sorted(lims) or len(set(lims)) != len(lims):
        raise ValueError(f"{key}: {limit_key} in rising order")
    return out
