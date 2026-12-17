"""
Phase 14 E-0: India income tax on salary (TDS), by financial year and regime.

The slabs are data (app setting "income_tax"), seeded here. HR can change them for a year
(Settings), and a tax advisor should confirm each new year's values.

  fy_of(year, month)                  "2026-27" for Apr 2026 .. Mar 2027
  rules_for(db, fy, regime)           the slabs, standard deduction, 87A rebate, surcharge, cess
  annual_tax(taxable, rules)          tax on a year's taxable income (with 87A and marginal relief)
  monthly_tds(db, emp, year, month,   the month's TDS: (the year's projected tax - TDS already
              gross_now, full_month)  deducted this year) spread over the months left (annualised)
"""
from __future__ import annotations

import json
from datetime import date, datetime
from copy import deepcopy

from sqlalchemy.orm import Session

KEY = "income_tax"
INF = 10 ** 15

# Budget 2025: from FY 2025-26 the new regime has no tax up to ₹12 L taxable (87A ₹60,000)
NEW_2025 = {"slabs": [[400_000, 0.0], [800_000, 0.05], [1_200_000, 0.10], [1_600_000, 0.15], [2_000_000, 0.20],
                      [2_400_000, 0.25], [INF, 0.30]],
            "standard_deduction": 75_000, "rebate_limit": 1_200_000, "rebate_max": 60_000, "marginal_relief": True,
            "surcharge": [[5_000_000, 0.10], [10_000_000, 0.15], [20_000_000, 0.25]], "cess": 0.04}
OLD_2025 = {"slabs": [[250_000, 0.0], [500_000, 0.05], [1_000_000, 0.20], [INF, 0.30]],
            "standard_deduction": 50_000, "rebate_limit": 500_000, "rebate_max": 12_500, "marginal_relief": False,
            "surcharge": [[5_000_000, 0.10], [10_000_000, 0.15], [20_000_000, 0.25], [50_000_000, 0.37]], "cess": 0.04}
NEW_2024 = {"slabs": [[300_000, 0.0], [700_000, 0.05], [1_000_000, 0.10], [1_200_000, 0.15], [1_500_000, 0.20],
                      [INF, 0.30]],
            "standard_deduction": 75_000, "rebate_limit": 700_000, "rebate_max": 25_000, "marginal_relief": True,
            "surcharge": [[5_000_000, 0.10], [10_000_000, 0.15], [20_000_000, 0.25]], "cess": 0.04}
# Phase 14 E: the deductions and exemptions (old regime), per year
LIMITS = {"80c": 150_000, "80d_self": 25_000, "80d_self_senior": 50_000, "80d_parents": 25_000,
          "80d_parents_senior": 50_000, "80ccd1b": 50_000, "24b": 200_000, "pt": 2_500,
          "hra_metro": 0.50, "hra_other": 0.40, "hra_rent_over_basic": 0.10, "landlord_pan_above": 100_000}
DEFAULTS = {
    "2024-25": {"new": NEW_2024, "old": OLD_2025, "limits": LIMITS},
    "2025-26": {"new": NEW_2025, "old": OLD_2025, "limits": LIMITS},
    # Not confirmed: the FY 2025-26 values carried forward; a tax advisor should confirm (Settings)
    "2026-27": {"new": NEW_2025, "old": OLD_2025, "limits": LIMITS, "to_confirm": True},
}
REGIMES = ("new", "old")


def fy_of(year: int, month: int) -> str:
    start = year if month >= 4 else year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def fy_months(year: int, month: int) -> list[tuple[int, int]]:
    """The (year, month) pairs of the financial year that holds year/month, April first."""
    start = year if month >= 4 else year - 1
    return [(start, m) for m in range(4, 13)] + [(start + 1, m) for m in range(1, 4)]


def _saved(db: Session) -> dict:
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, KEY)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def years(db: Session) -> dict:
    """Every financial year with its regimes (the saved values over the defaults)."""
    out = deepcopy(DEFAULTS)
    for fy, v in _saved(db).items():
        out[fy] = {**out.get(fy, {}), **v}
    return out


def rules_for(db: Session, fy: str, regime: str = "new") -> dict:
    ys = years(db)
    if fy not in ys:                                   # a year not set up: the latest one known
        fy = sorted(ys)[-1]
    return {**ys[fy][regime if regime in REGIMES else "new"], "fy": fy, "to_confirm": bool(ys[fy].get("to_confirm"))}


def limits_for(db: Session, fy: str) -> dict:
    ys = years(db)
    if fy not in ys:
        fy = sorted(ys)[-1]
    return {**LIMITS, **(ys[fy].get("limits") or {})}


def rules_version(db: Session) -> str:
    """When the saved rules last changed (the If-Match check of a rules edit)."""
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, KEY)
    return row.updated_at.isoformat() if row is not None and row.updated_at else "defaults"


def save_year(db: Session, fy: str, values: dict) -> dict:
    from app.models.app_setting import AppSetting
    saved = _saved(db)
    saved[fy] = {**saved.get(fy, {}), **values, "to_confirm": False}
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(saved)))
    else:
        row.value = json.dumps(saved)
    db.commit()
    return years(db)[fy]


def _slab_tax(taxable: float, slabs: list) -> float:
    tax, prev = 0.0, 0.0
    for limit, rate in slabs:
        if taxable <= prev:
            break
        tax += (min(taxable, limit) - prev) * rate
        prev = limit
    return tax


def annual_tax(taxable: float, r: dict) -> float:
    """Tax for a year's taxable income: slabs, 87A rebate (with marginal relief), surcharge, cess."""
    taxable = max(0.0, float(taxable))
    tax = _slab_tax(taxable, r["slabs"])
    if taxable <= r["rebate_limit"]:
        tax = max(0.0, tax - r["rebate_max"])
    elif r.get("marginal_relief"):                     # just above the limit: never more than the income above it
        tax = min(tax, taxable - r["rebate_limit"])
    rate = 0.0
    for above, s in r.get("surcharge") or []:
        if taxable > above:
            rate = s
    tax += tax * rate
    return round(tax * (1 + r["cess"]), 2)


def ytd_before(db: Session, employee_id: int, months: list[tuple[int, int]], rows) -> list:
    """28 P: the old payroll's months among `months` that have no payslip here (a mid-year switch)."""
    from app.models.payroll import YtdFigure
    if not months:
        return []
    have = {(r.year, r.month) for r in rows}
    keys = [y * 100 + m for y, m in months if (y, m) not in have]
    if not keys:
        return []
    return db.query(YtdFigure).filter(YtdFigure.employee_id == employee_id,
                                      (YtdFigure.year * 100 + YtdFigure.month).in_(keys)).all()


def ytd_missing(db: Session, employee, year: int, month: int, go_live: date | None) -> list[tuple[int, int]]:
    """45 E: this financial year's months before go-live (and after joining) with neither a payslip here
    nor the old payroll's figures entered: the TDS projection misses that pay."""
    from app.models.payroll import PayrollRecord, YtdFigure
    if go_live is None:
        return []
    fy_start = date(year if month >= 4 else year - 1, 4, 1)
    upto = min(date(year, month, 1), date(go_live.year, go_live.month, 1))
    jd = getattr(employee, "join_date", None)
    jd = jd.date() if isinstance(jd, datetime) else jd
    months, d = [], fy_start
    while d < upto:
        if not jd or (d.year, d.month) >= (jd.year, jd.month):
            months.append((d.year, d.month))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    if not months:
        return []
    keys = [y * 100 + m for y, m in months]
    have = {(r.year, r.month) for r in db.query(PayrollRecord.year, PayrollRecord.month).filter(
        PayrollRecord.employee_id == employee.id, (PayrollRecord.year * 100 + PayrollRecord.month).in_(keys))}
    have |= {(r.year, r.month) for r in db.query(YtdFigure.year, YtdFigure.month).filter(
        YtdFigure.employee_id == employee.id, (YtdFigure.year * 100 + YtdFigure.month).in_(keys))}
    return [ym for ym in months if ym not in have]


def monthly_tds(db: Session, employee, year: int, month: int, gross_now: float, full_month: float | None = None,
                regime: str = "new", other_income: float = 0.0, deductions: float = 0.0,
                exclude_record_id: int | None = None, prior_tds: float = 0.0) -> tuple[float, dict]:
    """The month's TDS and how it was worked out (annualised: this year's paid salary and TDS,
    this month, and the months left at the full monthly pay)."""
    from app.models.payroll import PayrollRecord
    months = fy_months(year, month)
    idx = months.index((year, month))
    before = months[:idx]
    keys = [y * 100 + m for y, m in before]
    rows = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee.id,
                                           (PayrollRecord.year * 100 + PayrollRecord.month).in_(keys)).all()
            if keys else [])
    # 26 E: this month's off-cycle payslips (a bonus paid on the 20th) count as paid, with their TDS
    rows = rows + (db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee.id, PayrollRecord.year == year,
                                                  PayrollRecord.month == month,
                                                  PayrollRecord.run_kind == "off_cycle").all())
    if exclude_record_id:
        rows = [r for r in rows if r.id != exclude_record_id]
    paid_gross = sum(float(r.gross_salary or 0) for r in rows)
    paid_tds = sum(float(r.tds or 0) for r in rows)
    for y in ytd_before(db, employee.id, before, rows):  # 28 P: months the old payroll paid
        paid_gross += float(y.gross or 0)
        paid_tds += float(y.tds or 0)
    left = len(months) - idx                             # this month and the ones after
    later = float(full_month if full_month is not None else gross_now) * (left - 1)
    annual_gross = paid_gross + float(gross_now) + later + float(other_income or 0)
    r = rules_for(db, fy_of(year, month), regime)
    taxable = max(0.0, annual_gross - r["standard_deduction"] - float(deductions or 0))
    tax = annual_tax(taxable, r)
    tds = round(max(0.0, tax - paid_tds - float(prior_tds or 0)) / left, 2) if left else 0.0
    return tds, {"fy": r["fy"], "regime": regime, "annual_gross": round(annual_gross, 2), "taxable": round(taxable, 2),
                 "annual_tax": tax, "tds_so_far": round(paid_tds, 2), "months_left": left,
                 "prior_tds": round(float(prior_tds or 0), 2), "deductions": round(float(deductions or 0), 2),
                 "other_income": round(float(other_income or 0), 2),
                 "standard_deduction": r["standard_deduction"], "to_confirm": r["to_confirm"]}


def lump_sum_tds(db: Session, employee, year: int, month: int, amount: float, full_month: float,
                 regime: str = "new", other_income: float = 0.0, deductions: float = 0.0,
                 exclude_record_id: int | None = None) -> tuple[float, dict]:
    """26 E: TDS on a one-time payment: the year's tax with it, minus the year's tax without it. The year is
    what was paid so far (every payslip, this month's too), the regular pay still to come, and other income."""
    from app.models.payroll import PayrollRecord
    months = fy_months(year, month)
    idx = months.index((year, month))
    keys = [y * 100 + m for y, m in months[:idx + 1]]
    rows = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee.id,
                                           (PayrollRecord.year * 100 + PayrollRecord.month).in_(keys)).all())
    rows = [r for r in rows if r.id != exclude_record_id]
    regular_now = any(r.run_kind == "regular" and (r.year, r.month) == (year, month) for r in rows)
    later = len(months) - idx - 1
    base = (sum(float(r.gross_salary or 0) for r in rows) + (0.0 if regular_now else float(full_month))
            + float(full_month) * later + float(other_income or 0))
    r = rules_for(db, fy_of(year, month), regime)
    std = r["standard_deduction"] + float(deductions or 0)
    without = annual_tax(max(0.0, base - std), r)
    with_it = annual_tax(max(0.0, base + float(amount) - std), r)
    tds = round(max(0.0, with_it - without), 2)
    return tds, {"fy": r["fy"], "regime": regime, "annual_without": round(base, 2), "tax_without": without,
                 "tax_with": with_it, "to_confirm": r["to_confirm"]}
