"""
Roadmap 26 D: salary structures, the CTC breakup and the CTC calculator (India).

A structure is a list of lines (components):
  kind   earning (in gross) or employer (in the CTC, not in gross)
  calc   fixed · pct_ctc (% of CTC) · pct_basic (% of the Basic line) · pct_wages (% of Basic + DA and the other
         wage lines) · balance (one earning line takes what is left of the gross) · statutory (employer PF,
         employer ESI, employer LWF: from the rules)
  flags  pf (in PF wages), esi (in ESI wages), wage (counts as "wages": Basic, DA, retaining allowance),
         by_day (paid by the month's paid days; off = paid in full when any day is paid)

Someone on a structure has employees.monthly_salary = the monthly GROSS. compute() splits a gross into the
lines and works out the employer's part, so the CTC follows from the gross; gross_for_ctc() goes the other way
(the calculator, offers, "new CTC"). Without a structure nothing changes: monthly_salary is the basic, plus
40 % HRA (payroll_service).

  clean_components / save_structure / structures / ensure_starters
  compute(components, gross, ctx, overrides) -> Breakup        gross_for_ctc(components, ctc, ctx, overrides)
  assignment_for / breakup_of / wages_monthly / record_wages    what the rest of payroll reads
  assign / change_ctc / employee_view / calculator              the pages
"""
from __future__ import annotations

import calendar
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.salary import EmployeeStructure, SalaryStructure

PF_RATE = 0.12
ESI_EMPLOYEE = 0.0075
ESI_EMPLOYER = 0.0325
ESI_LIMIT = 21_000.0
KINDS = ("earning", "employer")
CALCS = ("fixed", "pct_ctc", "pct_basic", "pct_wages", "balance", "statutory")
STATUTORY = {"employer_pf": "Employer PF", "employer_esi": "Employer ESI", "lwf_employer": "Employer LWF",
             "insurance": "Group insurance (employer)"}
CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,19}$")
LABOUR_CODE_SHARE = 0.50

# What "Add a line" offers (label, kind, calc, value, flags)
CATALOGUE = {
    "basic":        {"label": "Basic", "kind": "earning", "calc": "pct_ctc", "value": 50, "pf": True, "esi": True, "wage": True},
    "da":           {"label": "Dearness allowance (DA / VDA)", "kind": "earning", "calc": "fixed", "value": 0, "pf": True,
                     "esi": True, "wage": True},
    "hra":          {"label": "House rent allowance (HRA)", "kind": "earning", "calc": "pct_basic", "value": 40, "esi": True},
    "conveyance":   {"label": "Conveyance allowance", "kind": "earning", "calc": "fixed", "value": 1600, "esi": True},
    "special":      {"label": "Special allowance", "kind": "earning", "calc": "balance", "value": 0, "esi": True},
    "employer_pf":  {"label": "Employer PF", "kind": "employer", "calc": "statutory", "value": 0},
    "employer_esi": {"label": "Employer ESI", "kind": "employer", "calc": "statutory", "value": 0},
    "gratuity":     {"label": "Gratuity", "kind": "employer", "calc": "pct_wages", "value": 4.81},
    "lwf_employer": {"label": "Employer LWF", "kind": "employer", "calc": "statutory", "value": 0},
    "insurance":    {"label": "Group insurance (employer)", "kind": "employer", "calc": "statutory", "value": 0},
}


def _line(code: str, **kw) -> dict:
    base = {"code": code, "pf": False, "esi": False, "wage": False, "by_day": True, **CATALOGUE.get(code, {})}
    return {**base, **kw}


STARTERS = [
    {"name": "Factory worker (Basic + DA)",
     "description": "Basic takes the gross after DA and HRA, so PF and gratuity are on most of the pay. "
                    "Set DA per state notification.",
     "components": [_line("basic", calc="balance", value=0), _line("da"), _line("hra", value=5),
                    _line("employer_pf"), _line("employer_esi"), _line("gratuity")]},
    {"name": "Staff (Basic 50 %, HRA, Special)",
     "description": "Basic is half of the CTC, HRA 40 % of basic (50 % in a metro), the rest special allowance.",
     "components": [_line("basic"), _line("hra"), _line("special"), _line("employer_pf"), _line("employer_esi"),
                    _line("gratuity")]},
    {"name": "Today's rule (Basic + 40 % HRA)",
     "description": "The same split as payroll without a structure: gross = basic + 40 % HRA.",
     "components": [_line("basic", calc="balance", value=0), _line("hra"), _line("employer_pf"), _line("employer_esi")]},
]


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _bool(v, default=False) -> bool:
    return default if v is None else bool(v)


# ─────────────────────────────────────────────────────────────── the template

def clean_components(raw) -> list[dict]:
    """The lines, checked. Raises a field error (body.components.<i>.<field>)."""
    if not isinstance(raw, list) or not raw:
        raise _err(["components"], "Add the lines of the structure (Basic first)")
    if len(raw) > 30:
        raise _err(["components"], "At most 30 lines")
    out, seen = [], set()
    for i, c in enumerate(raw):
        if not isinstance(c, dict):
            raise _err(["components", i], "A line")
        code = str(c.get("code") or "").strip().lower()
        if not CODE_RE.match(code):
            raise _err(["components", i, "code"], "Small letters, digits and _ (up to 20), starting with a letter")
        if code in seen:
            raise _err(["components", i, "code"], f"'{code}' is already a line")
        seen.add(code)
        cat = CATALOGUE.get(code, {})
        label = str(c.get("label") or cat.get("label") or "").strip()[:60]
        if len(label) < 2:
            raise _err(["components", i, "label"], "The name shown on the payslip")
        kind = c.get("kind") or cat.get("kind") or "earning"
        if kind not in KINDS:
            raise _err(["components", i, "kind"], "Earning (in gross) or employer (in the CTC)")
        calc = c.get("calc") or cat.get("calc") or "fixed"
        if calc not in CALCS:
            raise _err(["components", i, "calc"], "Fixed, % of CTC, % of basic, % of wages, balance or statutory")
        if code in STATUTORY and (calc != "statutory" or kind != "employer"):
            raise _err(["components", i, "calc"], f"{STATUTORY[code]} is worked out from the rules (statutory)")
        if calc == "statutory" and code not in STATUTORY:
            raise _err(["components", i, "calc"], "Only employer PF, employer ESI and employer LWF are statutory")
        try:
            value = round(float(c.get("value") if c.get("value") not in (None, "") else cat.get("value") or 0), 4)
        except (TypeError, ValueError):
            raise _err(["components", i, "value"], "A number") from None
        if value < 0 or value > (100 if calc.startswith("pct") else 100_000_000):
            raise _err(["components", i, "value"], "0 to 100 (%)" if calc.startswith("pct") else "0 or more")
        line = {"code": code, "label": label, "kind": kind, "calc": calc, "value": value,
                "pf": _bool(c.get("pf"), cat.get("pf", False)), "esi": _bool(c.get("esi"), cat.get("esi", False)),
                "wage": _bool(c.get("wage"), cat.get("wage", False)), "by_day": _bool(c.get("by_day"), True)}
        if kind == "employer":
            line.update(pf=False, esi=False, wage=False)
            if calc == "balance":
                raise _err(["components", i, "calc"], "Only an earning line can take the balance")
        if code == "basic":
            if kind != "earning" or calc in ("pct_basic", "pct_wages", "statutory"):
                raise _err(["components", i, "calc"], "Basic is fixed, a % of CTC, or the balance")
            line["wage"] = True
        if calc == "pct_wages" and line["wage"]:
            raise _err(["components", i, "calc"], "A wage line can't be a % of wages")
        out.append(line)
    if "basic" not in seen:
        raise _err(["components"], "A structure needs a Basic line (code basic)")
    balances = [c for c in out if c["calc"] == "balance"]
    if len(balances) != 1:
        raise _err(["components"], "Exactly one earning line takes the balance (e.g. Special allowance)")
    return out


def _entity_check(db: Session, entity_id) -> int | None:
    if entity_id in (None, ""):
        return None
    from app.models.org import LegalEntity
    ent = db.get(LegalEntity, int(entity_id))
    if ent is None:
        raise _err(["entity_id"], "That company was not found")
    if ent.payroll_pack != "india":
        raise _err(["entity_id"], "Salary structures are for Indian companies (Gulf pay uses contract allowances)")
    from app.services.org_scope import visible_entity_ids
    ids = visible_entity_ids(db)
    if ids is not None and ent.id not in ids:
        raise _err(["entity_id"], "That company was not found")
    return ent.id


def used_counts(db: Session) -> dict[int, int]:
    """People on each structure this month."""
    t = date.today()
    out: dict[int, int] = {}
    for emp_id, a in _current_rows(db, t.year, t.month).items():
        if a.structure_id:
            out[a.structure_id] = out.get(a.structure_id, 0) + 1
    return out


def _current_rows(db: Session, year: int, month: int) -> dict[int, EmployeeStructure]:
    key = year * 12 + month
    best: dict[int, EmployeeStructure] = {}
    for a in db.query(EmployeeStructure).all():
        k = a.from_year * 12 + a.from_month
        if k <= key and (a.employee_id not in best or k > best[a.employee_id].from_year * 12 + best[a.employee_id].from_month):
            best[a.employee_id] = a
    return best


def structure_view(s: SalaryStructure, used: int | None = None) -> dict:
    return {"id": s.id, "name": s.name, "entity_id": s.entity_id, "description": s.description,
            "components": s.components or [], "is_active": bool(s.is_active), "used": used or 0,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None}


def ensure_starters(db: Session) -> None:
    if db.query(SalaryStructure.id).first() is None:
        for st in STARTERS:
            db.add(SalaryStructure(name=st["name"], description=st["description"],
                                   components=clean_components(st["components"]), is_active=True))
        db.commit()


def structures(db: Session, include_inactive: bool = False) -> list[dict]:
    ensure_starters(db)
    used = used_counts(db)
    q = db.query(SalaryStructure)
    if not include_inactive:
        q = q.filter(SalaryStructure.is_active == True)  # noqa: E712
    from app.services.org_scope import visible_entity_ids
    ids = visible_entity_ids(db)
    if ids is not None:                                     # scoped HR: their companies' and the shared ones
        q = q.filter((SalaryStructure.entity_id.is_(None)) | (SalaryStructure.entity_id.in_(ids)))
    return [structure_view(s, used.get(s.id)) for s in q.order_by(SalaryStructure.name).all()]


def structure_for(db: Session, sid: int, change: bool = False) -> SalaryStructure:
    """A structure this HR may see (404 outside their companies); a shared one is changed by group HR only."""
    from fastapi import HTTPException
    from app.services.org_scope import visible_entity_ids
    s = db.get(SalaryStructure, sid)
    ids = visible_entity_ids(db)
    if s is None or (ids is not None and s.entity_id is not None and s.entity_id not in ids):
        raise HTTPException(404, "Salary structure not found")
    if change and ids is not None and s.entity_id is None:
        raise HTTPException(403, "A structure for all companies: HR for every company changes it")
    return s


def save_structure(db: Session, hr: Employee, data: dict, s: SalaryStructure | None = None, request=None) -> SalaryStructure:
    new = s is None
    if new:
        s = SalaryStructure(created_by=hr.id, is_active=True)
    if new or "name" in data:
        name = str(data.get("name") or "").strip()[:80]
        if len(name) < 2:
            raise _err(["name"], "A name, e.g. Factory worker")
        s.name = name
    if new or "entity_id" in data:
        s.entity_id = _entity_check(db, data.get("entity_id"))
    clash = (db.query(SalaryStructure).filter(func.lower(SalaryStructure.name) == s.name.lower(), SalaryStructure.entity_id.is_(s.entity_id)
                                              if s.entity_id is None else SalaryStructure.entity_id == s.entity_id)
             .filter(SalaryStructure.id != (s.id or -1)).first())
    if clash is not None:
        raise _err(["name"], "Another structure has this name")
    if "description" in data:
        s.description = (str(data.get("description") or "").strip()[:300]) or None
    if new or "components" in data:
        s.components = clean_components(data.get("components"))
    if "is_active" in data and data["is_active"] is not None:
        s.is_active = bool(data["is_active"])
    if new:
        db.add(s)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "salary_structure_saved", hr.id, {"structure_id": s.id, "name": s.name, "new": new},
               request=request, resource_type="salary_structure", resource_id=s.id)
    return s


# ─────────────────────────────────────────────────────────────── the breakup

@dataclass
class Ctx:
    """What a breakup needs besides the template: the company's rules and the site's state."""
    pf_ceiling: float = 25_000.0
    pf_full: bool = False
    esi_limit: float = ESI_LIMIT
    lwf_employer: float = 0.0          # a month's average (LWF is paid in some months only)
    insurance_employer: float = 0.0    # 28 M: the employer's premium a month (the plans covering the person)
    state: str | None = None
    currency: str = "INR"
    dp: int = 2
    entity_id: int | None = None


def ctx_for(db: Session, emp=None, on: date | None = None, entity=None, state: str | None = None) -> Ctx:
    from app.services import india_compliance, org_scope
    if entity is None and emp is not None:
        entity = org_scope.entity_of(db, emp)
    rules = india_compliance.rules_of(entity)
    if state is None and emp is not None:
        state = india_compliance.state_of(db, emp)
    on = on or date.today()
    lwf = 0.0
    if state:
        lwf = sum(india_compliance.lwf(db, state, m, on)[1] for m in range(1, 13)) / 12
    ins = 0.0
    if emp is not None and getattr(emp, "id", None):
        from app.services import benefits                  # 28 M
        ins = benefits.employer_monthly(db, emp, on)
    ceiling = float(rules.get("pf_wage_ceiling") or 0)
    if ceiling:                                         # the month's (15,000 before 17 Sep 2026)
        ceiling = india_compliance.capped_wage({**rules, "pf_on_full_basic": False}, 10 ** 12, on.year, on.month)
    return Ctx(pf_ceiling=ceiling, pf_full=bool(rules.get("pf_on_full_basic")),
               esi_limit=float(rules.get("esi_wage_limit") or ESI_LIMIT), lwf_employer=round(lwf, 2), state=state,
               insurance_employer=ins,
               currency=(entity.currency if entity else "INR") or "INR", entity_id=entity.id if entity else None)


@dataclass
class Breakup:
    lines: list[dict] = field(default_factory=list)     # earnings first, then employer: {code, label, kind, monthly, annual, ...}
    gross: float = 0.0
    employer_total: float = 0.0
    ctc_monthly: float = 0.0
    ctc_annual: float = 0.0
    basic: float = 0.0
    hra: float = 0.0
    wages: float = 0.0                  # Basic + DA and the other wage lines
    pf_wages: float = 0.0               # before the ceiling
    pf_capped: float = 0.0
    esi_wages: float = 0.0
    esi_applies: bool = False
    employee_pf: float = 0.0
    employee_esi: float = 0.0
    short: float = 0.0                  # > 0: the other lines take more than the gross
    warnings: list[str] = field(default_factory=list)

    def amount(self, code: str) -> float:
        return next((x["monthly"] for x in self.lines if x["code"] == code), 0.0)

    def as_dict(self) -> dict:
        return {"lines": self.lines, "gross": self.gross, "employer_total": self.employer_total,
                "ctc_monthly": self.ctc_monthly, "ctc_annual": self.ctc_annual, "basic": self.basic, "hra": self.hra,
                "wages": self.wages, "pf_wages": self.pf_wages, "esi_wages": self.esi_wages,
                "esi_applies": self.esi_applies, "employee_pf": self.employee_pf, "employee_esi": self.employee_esi,
                "short": self.short, "warnings": self.warnings}


def _earnings(comps: list[dict], ctc: float, x: float, ov: dict) -> tuple[dict, float]:
    a: dict[str, float] = {}
    earn = [c for c in comps if c["kind"] == "earning"]
    for c in earn:
        if c["code"] in ov and c["calc"] != "balance":
            a[c["code"]] = float(ov[c["code"]])
        elif c["calc"] == "fixed":
            a[c["code"]] = c["value"]
        elif c["calc"] == "pct_ctc":
            a[c["code"]] = c["value"] / 100 * ctc
        elif c["calc"] == "balance":
            a[c["code"]] = x
    basic = a.get("basic", 0.0)
    for c in earn:
        if c["calc"] == "pct_basic" and c["code"] not in ov:
            a[c["code"]] = c["value"] / 100 * basic
    wages = sum(a.get(c["code"], 0.0) for c in earn if c["wage"])
    for c in earn:
        if c["calc"] == "pct_wages" and c["code"] not in ov:
            a[c["code"]] = c["value"] / 100 * wages
    return a, wages


def _employer(comps: list[dict], a: dict, wages: float, ctc: float, ctx: Ctx, ov: dict) -> tuple[dict, dict]:
    earn = [c for c in comps if c["kind"] == "earning"]
    pf_wage = sum(a.get(c["code"], 0.0) for c in earn if c["pf"])
    capped = pf_wage if (ctx.pf_full or not ctx.pf_ceiling) else min(pf_wage, ctx.pf_ceiling)
    esi_base = sum(a.get(c["code"], 0.0) for c in earn if c["esi"])
    esi_on = 0 < esi_base <= ctx.esi_limit + 1e-9
    basic = a.get("basic", 0.0)
    out = {}
    for c in comps:
        if c["kind"] != "employer":
            continue
        code = c["code"]
        if code in ov and c["calc"] != "statutory":
            out[code] = float(ov[code])
        elif code == "employer_pf":
            out[code] = PF_RATE * capped
        elif code == "employer_esi":
            out[code] = ESI_EMPLOYER * esi_base if esi_on else 0.0
        elif code == "lwf_employer":
            out[code] = ctx.lwf_employer
        elif code == "insurance":
            out[code] = ctx.insurance_employer
        elif c["calc"] == "fixed":
            out[code] = c["value"]
        elif c["calc"] == "pct_ctc":
            out[code] = c["value"] / 100 * ctc
        elif c["calc"] == "pct_basic":
            out[code] = c["value"] / 100 * basic
        elif c["calc"] == "pct_wages":
            out[code] = c["value"] / 100 * wages
    return out, {"pf_wage": pf_wage, "capped": capped, "esi_base": esi_base, "esi_on": esi_on}


def compute(components: list[dict], gross: float, ctx: Ctx, overrides: dict | None = None) -> Breakup:
    """A full month's lines for a monthly gross (CTC = gross + the employer's lines; % of CTC lines and the CTC
    are solved together). Amounts rounded; the balance line takes the rounding."""
    ov = {k: float(v) for k, v in (overrides or {}).items()}
    if ctx.insurance_employer and not any(c["code"] == "insurance" for c in components):   # 28 M
        components = [*components, {**CATALOGUE["insurance"], "code": "insurance", "pf": False, "esi": False,
                                    "wage": False, "by_day": False}]
    gross = max(0.0, float(gross or 0))
    ctc = gross * 1.2
    a, wages, er, info = {}, 0.0, {}, {}
    for _ in range(200):
        a0, _w = _earnings(components, ctc, 0.0, ov)
        a1, _w = _earnings(components, ctc, 1.0, ov)
        slope = sum(a1.values()) - sum(a0.values())
        x = (gross - sum(a0.values())) / slope if slope else 0.0
        a, wages = _earnings(components, ctc, x, ov)
        er, info = _employer(components, a, wages, ctc, ctx, ov)
        new_ctc = gross + sum(er.values())
        if abs(new_ctc - ctc) < 1e-7:
            ctc = new_ctc
            break
        ctc = new_ctc
    dp = ctx.dp
    bal = next(c["code"] for c in components if c["calc"] == "balance")
    rounded = {k: round(v, dp) for k, v in a.items()}
    rounded[bal] = round(gross - sum(v for k, v in rounded.items() if k != bal), dp)
    short = round(-rounded[bal], dp) if rounded[bal] < -0.004 else 0.0
    er_r = {k: round(v, dp) for k, v in er.items()}
    br = Breakup()
    for c in components:
        m = rounded.get(c["code"]) if c["kind"] == "earning" else er_r.get(c["code"], 0.0)
        m = float(m or 0.0)
        br.lines.append({"code": c["code"], "label": c["label"], "kind": c["kind"], "calc": c["calc"],
                         "monthly": m, "annual": round(m * 12, dp), "pf": c["pf"], "esi": c["esi"], "wage": c["wage"],
                         "by_day": c["by_day"], "override": c["code"] in ov})
    br.gross = round(gross, dp)
    br.employer_total = round(sum(er_r.values()), dp)
    br.ctc_monthly = round(br.gross + br.employer_total, dp)
    br.ctc_annual = round(br.ctc_monthly * 12, dp)
    br.basic = rounded.get("basic", 0.0)
    br.hra = rounded.get("hra", 0.0)
    br.wages = round(sum(rounded.get(c["code"], 0.0) for c in components if c["kind"] == "earning" and c["wage"]), dp)
    br.pf_wages = round(info.get("pf_wage", 0.0), dp)
    br.pf_capped = round(info.get("capped", 0.0), dp)
    br.esi_wages = round(info.get("esi_base", 0.0), dp)
    br.esi_applies = bool(info.get("esi_on"))
    br.employee_pf = round(PF_RATE * br.pf_capped, dp)
    br.employee_esi = round(ESI_EMPLOYEE * br.esi_wages, dp) if br.esi_applies else 0.0
    br.short = short
    cur = ctx.currency
    if short:
        label = next(c["label"] for c in components if c["code"] == bal)
        br.warnings.append(f"Too low for this structure: the other lines take {cur} {short:,.2f} a month more than the "
                           f"gross, so {label} would be below 0.")
    if br.gross > 0 and br.wages < LABOUR_CODE_SHARE * br.gross - 0.005:
        pct = br.wages / br.gross * 100
        br.warnings.append(f"Wages (Basic + DA) are {pct:.0f} % of the pay. Under the Labour Codes the allowances above "
                           "50 % count as wages for PF and gratuity (an advisor confirms).")
    return br


def _bisect(pred, lo: float, hi: float, steps: int = 60) -> float:
    """The largest x in [lo, hi] with pred(x) true (pred true at lo, monotone on the range)."""
    for _ in range(steps):
        mid = (lo + hi) / 2
        if pred(mid):
            lo = mid
        else:
            hi = mid
    return lo


def gross_for_ctc(components: list[dict], ctc_annual: float, ctx: Ctx, overrides: dict | None = None) -> float:
    """The monthly gross whose CTC is ctc_annual. Where ESI makes two answers possible (just over the ESI wage
    limit), the higher gross (no ESI) is taken."""
    target = max(0.0, float(ctc_annual or 0))
    top = target / 12
    if top <= 0:
        return 0.0

    def ctc_of(g):
        return compute(components, g, ctx, overrides).ctc_annual

    def fits(g):
        return ctc_of(g) <= target + 0.005
    if not any(c["code"] == "employer_esi" for c in components):
        return round(_bisect(fits, 0.0, top), 2)
    edge = _bisect(lambda g: compute(components, g, ctx, overrides).esi_wages <= ctx.esi_limit, 0.0, top)
    if edge >= top - 0.01:
        return round(_bisect(fits, 0.0, top), 2)
    above = edge + 0.01
    if fits(above):
        return round(_bisect(fits, above, top), 2)
    return round(_bisect(fits, 0.0, edge), 2)


def take_home(db: Session, br: Breakup, ctx: Ctx, regime: str = "new", on: date | None = None) -> dict:
    """A month's estimate: gross less employee PF, ESI, PT (the state's slabs, averaged over the year) and TDS
    (the year's tax on 12 x gross, the regime's standard deduction; old regime also 80C for PF, up to the limit)."""
    from app.services import income_tax, india_compliance
    on = on or date.today()
    pt = 0.0
    if ctx.state:
        pt = sum(india_compliance.professional_tax(db, ctx.state, br.gross, m, on) for m in range(1, 13)) / 12
    fy = income_tax.fy_of(on.year, on.month)
    regime = regime if regime in income_tax.REGIMES else "new"
    r = income_tax.rules_for(db, fy, regime)
    annual = br.gross * 12
    ded = 0.0
    if regime == "old":
        lim = income_tax.limits_for(db, fy)
        ded = min(float(lim["80c"]), br.employee_pf * 12) + min(float(lim["pt"]), pt * 12)
    taxable = max(0.0, annual - r["standard_deduction"] - ded)
    tax = income_tax.annual_tax(taxable, r)
    tds = round(tax / 12, 2)
    pt = round(pt, 2)
    net = round(br.gross - br.employee_pf - br.employee_esi - pt - tds, 2)
    return {"employee_pf": br.employee_pf, "employee_esi": br.employee_esi, "pt": pt, "tds": tds, "take_home": net,
            "annual_take_home": round(net * 12, 2), "regime": regime, "fy": r["fy"], "annual_tax": tax,
            "to_confirm": r["to_confirm"]}


# ─────────────────────────────────────────────────────────────── who is on what

def assignment_for(db: Session, employee_id: int, year: int, month: int) -> EmployeeStructure | None:
    key = year * 12 + month
    rows = db.query(EmployeeStructure).filter(EmployeeStructure.employee_id == employee_id).all()
    rows = [r for r in rows if r.from_year * 12 + r.from_month <= key]
    return max(rows, key=lambda r: r.from_year * 12 + r.from_month) if rows else None


def applies_to(db: Session, emp) -> str | None:
    """Why a structure can't apply to them (None = it can)."""
    from app.services import india_compliance, org_scope
    if (getattr(emp, "pay_basis", None) or "monthly") != "monthly":
        return "Salary structures are for monthly pay (not daily, hourly, piece rate or stipends)"
    if not india_compliance.is_indian(org_scope.entity_of(db, emp)):
        return "Salary structures are for Indian companies (Gulf pay uses contract allowances)"
    return None


def breakup_of(db: Session, emp, year: int | None = None, month: int | None = None, gross: float | None = None,
               ctx: Ctx | None = None) -> tuple[Breakup, EmployeeStructure] | None:
    """The person's full-month breakup in year/month (this month by default), or None (not on a structure)."""
    if getattr(emp, "id", None) is None:
        return None
    t = date.today()
    year, month = year or t.year, month or t.month
    a = assignment_for(db, emp.id, year, month)
    if a is None or a.structure is None or applies_to(db, emp):
        return None
    end = date(year, month, calendar.monthrange(year, month)[1])
    ctx = ctx or ctx_for(db, emp, end)
    if gross is not None:
        g = float(gross)
    else:
        g = salary_on(db, emp, end) if (year, month) > (t.year, t.month) else float(emp.monthly_salary or 0)
    return compute(a.structure.components or [], g, ctx, a.overrides or {}), a


def wages_monthly(db: Session, emp, on: date | None = None) -> float:
    """A full month's wages (Basic + DA): what the minimum wage, gratuity, bonus, encashment and the overtime
    rate are on. Without a structure: monthly_salary (the basic), as before."""
    on = on or date.today()
    got = breakup_of(db, emp, on.year, on.month)
    return got[0].wages if got else float(getattr(emp, "monthly_salary", 0) or 0)


def record_wages(r) -> float:
    """A payroll record's earned wages: its basic, plus the wage lines (DA, ...) of a structure."""
    return float(r.basic_salary or 0) + sum(float(i.get("amount") or 0) for i in (r.earning_items or [])
                                            if i.get("wage"))


def record_hra_basic(r) -> float:
    """The salary that HRA exemption is on (basic + DA)."""
    return record_wages(r)


# ─────────────────────────────────────────────────────────────── assigning

def _month_label(y: int, m: int) -> str:
    return f"{calendar.month_abbr[m]} {y}"


def _final_from(db: Session, employee_id: int, year: int, month: int):
    from app.models.payroll import PayrollRecord
    key = year * 100 + month
    rows = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.status == "final",
                                           PayrollRecord.run_kind == "regular", (PayrollRecord.year * 100 + PayrollRecord.month) >= key)
            .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).all())
    return rows[0] if rows else None


def clean_overrides(comps: list[dict], raw) -> dict:
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise _err(["overrides"], "Amounts by line")
    by = {c["code"]: c for c in comps}
    out = {}
    for code, v in raw.items():
        if v in (None, ""):
            continue
        c = by.get(code)
        if c is None:
            raise _err(["overrides", code], "Not a line of this structure")
        if c["calc"] in ("balance", "statutory"):
            raise _err(["overrides", code], "This line is worked out (it can't be set)")
        try:
            amt = round(float(v), 2)
        except (TypeError, ValueError):
            raise _err(["overrides", code], "A number") from None
        if amt < 0 or amt > 100_000_000:
            raise _err(["overrides", code], "0 or more")
        out[code] = amt
    return out


def _ctc_value(v) -> float | None:
    if v in (None, ""):
        return None
    try:
        x = round(float(v), 2)
    except (TypeError, ValueError):
        raise _err(["ctc_annual"], "A number") from None
    if not math.isfinite(x) or x <= 0 or x > 1_000_000_000:
        raise _err(["ctc_annual"], "The CTC a year, more than 0")
    return x


def salary_on(db: Session, emp: Employee, on: date) -> float:
    """monthly_salary in force on a day: later applied changes undone, scheduled (approved) ones due by then added."""
    from app.models.job import JobChange
    v = float(emp.monthly_salary or 0)
    rows = (db.query(JobChange).filter(JobChange.employee_id == emp.id, JobChange.kind != "edit",
                                       JobChange.status.in_(("applied", "approved")))
            .order_by(JobChange.effective_date.desc(), JobChange.id.desc()).all())
    rows = [c for c in rows if "monthly_salary" in (c.after or {})]
    undone = False
    for c in rows:
        if c.status == "applied" and c.effective_date > on and "monthly_salary" in (c.before or {}):
            v, undone = float(c.before["monthly_salary"] or 0), True
    if not undone:
        for c in reversed(rows):
            if c.status == "approved" and c.effective_date <= on:
                v = float(c.after["monthly_salary"] or 0)
    return v


def _dated_pay(db: Session, hr: Employee, emp: Employee, new_salary: float, eff: date, why: str) -> None:
    """monthly_salary changes meaning (basic <-> gross) from eff. A past or today's date: an applied, dated change
    (months before eff keep the old figure). A later date: a scheduled change, applied on the day (39 BUG-01)."""
    from app.models.job import JobChange
    from app.services import job_changes as jobs
    t = jobs.today()
    waiting = [c for c in db.query(JobChange).filter(JobChange.employee_id == emp.id, JobChange.kind != "edit",
                                                    JobChange.status.in_(jobs.OPEN), JobChange.effective_date >= eff)
               if "monthly_salary" in (c.after or {})]
    other = [c for c in waiting if c.source != "structure"]
    if other:
        d = min(c.effective_date for c in other)
        raise _err(["from_month"], f"A pay change from {d:%d %b %Y} is waiting: approve or cancel it first")
    for c in waiting:                                    # a newer structure choice replaces the scheduled one
        c.status = "cancelled"
    db.flush()
    if eff < t.replace(day=1) - timedelta(days=366) or eff > t + timedelta(days=366):
        raise _err(["from_month"], "Within a year of today")
    old = salary_on(db, emp, eff)
    if abs(old - new_salary) < 0.005:
        return
    jobs._check_date(db, emp, eff, ["monthly_salary"])
    ts = datetime.utcnow()
    later = eff > t
    db.add(JobChange(employee_id=emp.id, kind="pay_change", effective_date=eff, before={"monthly_salary": old},
                     after={"monthly_salary": new_salary}, status="approved" if later else "applied",
                     proposed_by=hr.id, decided_by=hr.id, decided_at=ts, applied_at=None if later else ts,
                     source="structure", reason=why[:500]))
    if not later:
        emp.monthly_salary = new_salary


def assign(db: Session, hr: Employee, emp: Employee, structure_id, year: int, month: int, ctc_annual=None,
           overrides=None, note: str | None = None, request=None) -> dict:
    """Put them on a structure (or back on today's rule, structure_id None) from a payroll month not yet final.
    No CTC: the gross they get now is kept (today's rule: basic x 1.4)."""
    if emp is None:
        raise HTTPException(404, "Employee not found")
    why = applies_to(db, emp)
    if why:
        raise _err(["structure_id"], why)
    if not (1 <= int(month) <= 12) or not (2000 <= int(year) <= 2100):
        raise _err(["from_month"], "A month")
    year, month = int(year), int(month)
    final = _final_from(db, emp.id, year, month)
    if final is not None:
        nxt = (final.year + (final.month == 12), final.month % 12 + 1)
        raise HTTPException(409, f"Payroll for {_month_label(final.year, final.month)} is final: start from "
                                 f"{_month_label(*nxt)}, or reopen that month first")
    from app.services.india_compliance import to_date
    eff = date(year, month, 1)
    joined = to_date(emp.join_date)
    if joined and joined > eff:
        if (joined.year, joined.month) != (year, month):
            raise _err(["from_month"], f"From their joining month ({_month_label(joined.year, joined.month)}) or later")
        eff = joined
    cur = assignment_for(db, emp.id, year, month)
    cur_struct = cur.structure if cur is not None and cur.structure_id else None
    ctc = _ctc_value(ctc_annual)
    ctx = ctx_for(db, emp, date(year, month, calendar.monthrange(year, month)[1]))
    salary = salary_on(db, emp, eff)
    if structure_id in (None, ""):
        if cur_struct is None:
            raise _err(["structure_id"], "They are not on a structure in that month")
        if ctc is not None:
            raise _err(["ctc_annual"], "A CTC is only for a structure")
        new_salary = round(salary / 1.4, 2)            # today's rule: the same gross as basic + 40 % HRA
        struct, ov = None, {}
        text = f"Back to today's rule from {_month_label(year, month)} (same gross)"
    else:
        struct = db.get(SalaryStructure, int(structure_id))
        if struct is None or not struct.is_active:
            raise _err(["structure_id"], "That structure was not found, or is not in use")
        if struct.entity_id and struct.entity_id != ctx.entity_id:
            raise _err(["structure_id"], "That structure is for another company")
        ov = clean_overrides(struct.components or [], overrides)
        if ctc is not None:
            new_salary = gross_for_ctc(struct.components, ctc, ctx, ov)
        elif cur_struct is not None:
            new_salary = salary
        else:
            new_salary = round(salary * 1.4, 2)        # keep today's gross (basic + 40 % HRA)
        if new_salary <= 0:
            raise _err(["ctc_annual"], "Set the CTC (they have no pay yet)")
        br = compute(struct.components, new_salary, ctx, ov)
        if br.short:
            raise _err(["ctc_annual"] if ctc is not None else ["structure_id"], br.warnings[0])
        text = f"{struct.name} from {_month_label(year, month)}" + (f", CTC {ctx.currency} {ctc:,.0f} a year" if ctc else "")
    _dated_pay(db, hr, emp, new_salary, eff, f"Salary structure: {text}")
    row = (db.query(EmployeeStructure).filter(EmployeeStructure.employee_id == emp.id,
                                              EmployeeStructure.from_year == year,
                                              EmployeeStructure.from_month == month).first())
    if row is None:
        row = EmployeeStructure(employee_id=emp.id, from_year=year, from_month=month)
        db.add(row)
    row.structure_id = struct.id if struct else None
    row.overrides = ov
    row.note = (note or "").strip()[:300] or None
    row.created_by, row.created_at = hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "salary_structure_assigned", hr.id,
               {"employee_id": emp.id, "structure_id": row.structure_id, "from": f"{year}-{month:02d}",
                "monthly_salary": new_salary, "ctc_annual": ctc, "overrides": ov},
               request=request, resource_type="employee", resource_id=emp.id)
    return employee_view(db, emp)


def change_ctc(db: Session, user: Employee, emp: Employee, ctc_annual, effective_date: date | None,
               reason: str | None = None, request=None):
    """A new CTC for someone on a structure: a pay change (Job changes) with the matching monthly gross."""
    from app.services import job_changes as jobs
    ctc = _ctc_value(ctc_annual)
    if ctc is None:
        raise _err(["ctc_annual"], "The new CTC a year")
    if effective_date is None:
        raise _err(["effective_date"], "From which day?")
    got = breakup_of(db, emp, effective_date.year, effective_date.month)
    if got is None:
        raise _err(["ctc_annual"], "They are not on a salary structure in that month: assign one first")
    _, a = got
    ctx = ctx_for(db, emp, effective_date)
    gross = gross_for_ctc(a.structure.components, ctc, ctx, a.overrides or {})
    br = compute(a.structure.components, gross, ctx, a.overrides or {})
    if br.short:
        raise _err(["ctc_annual"], br.warnings[0])
    jc = jobs.propose(db, user, emp, "pay_change", effective_date, {"monthly_salary": gross},
                      (reason or "").strip() or f"New CTC {ctx.currency} {ctc:,.0f} a year", request)
    return jc, br


def today_rule(basic, ent) -> dict:
    """No structure: Basic + 40 % HRA in an Indian company (as payroll pays), else the amount is the monthly pay."""
    from app.services import india_compliance
    b = float(basic or 0)
    if india_compliance.is_indian(ent):
        return {"basic": b, "hra": round(b * 0.4, 2), "gross": round(b * 1.4, 2)}
    return {"basic": b, "hra": 0.0, "gross": b}


def employee_view(db: Session, emp: Employee) -> dict:
    t = date.today()
    why = applies_to(db, emp)
    a = assignment_for(db, emp.id, t.year, t.month)
    from app.services import job_changes as jobs
    out = {"employee_id": emp.id, "pay_basis": emp.pay_basis or "monthly", "can_use": why is None, "why_not": why,
           "monthly_salary": float(emp.monthly_salary or 0), "currency": jobs.currency_of(db, emp),
           "structure": None, "from": None, "overrides": {}, "breakup": None, "take_home": None, "today_rule": None}
    got = breakup_of(db, emp)
    if got:
        br, a = got
        ctx = ctx_for(db, emp)
        out.update(structure={"id": a.structure.id, "name": a.structure.name},
                   **{"from": f"{a.from_year}-{a.from_month:02d}"}, overrides=a.overrides or {},
                   breakup=br.as_dict(), take_home=take_home(db, br, ctx))
        g = db.get(jobs.PayGrade, emp.grade_id) if emp.grade_id else None
        out["band"] = jobs.band_check(g, br.gross)
    elif why is None:
        from app.services import org_scope
        out["today_rule"] = today_rule(emp.monthly_salary, org_scope.entity_of(db, emp))
    hist = (db.query(EmployeeStructure).filter(EmployeeStructure.employee_id == emp.id)
            .order_by(EmployeeStructure.from_year.desc(), EmployeeStructure.from_month.desc()).all())
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_([h.created_by for h in hist if h.created_by]
                                                                               or [-1]))}
    out["history"] = [{"from": f"{h.from_year}-{h.from_month:02d}",
                       "structure": h.structure.name if h.structure else "Today's rule (Basic + 40 % HRA)",
                       "structure_id": h.structure_id, "overrides": h.overrides or {}, "note": h.note,
                       "by": names.get(h.created_by), "at": h.created_at.isoformat() if h.created_at else None}
                      for h in hist]
    return out


# ─────────────────────────────────────────────────────────────── offers

def ctx_for_location(db: Session, location_id: int | None) -> Ctx:
    from app.models.location import Location
    from app.services import org_scope
    loc = db.get(Location, location_id) if location_id else None
    return ctx_for(db, None, entity=org_scope.entity_of_location(db, loc), state=(loc.state or None) if loc else None)


def offer_pay(db: Session, structure_id, ctc_annual, location_id: int | None, pay_basis: str | None) -> tuple[float, Breakup] | None:
    """A joiner offered a CTC on a structure: (monthly gross, breakup). None: no structure (pay as typed)."""
    if structure_id in (None, ""):
        return None
    if (pay_basis or "monthly") != "monthly":
        raise _err(["salary_structure_id"], "A salary structure is for monthly pay")
    s = db.get(SalaryStructure, int(structure_id))
    if s is None or not s.is_active:
        raise _err(["salary_structure_id"], "That structure was not found, or is not in use")
    ctx = ctx_for_location(db, location_id)
    from app.models.org import LegalEntity
    ent = db.get(LegalEntity, ctx.entity_id) if ctx.entity_id else None
    if ent is not None and ent.payroll_pack != "india":
        raise _err(["salary_structure_id"], "Salary structures are for Indian companies (Gulf pay uses contract allowances)")
    if s.entity_id and s.entity_id != ctx.entity_id:
        raise _err(["salary_structure_id"], "That structure is for another company")
    ctc = _ctc_value(ctc_annual)
    if ctc is None:
        raise _err(["ctc_annual"], "The CTC a year")
    gross = gross_for_ctc(s.components or [], ctc, ctx)
    br = compute(s.components or [], gross, ctx)
    if br.short:
        raise _err(["ctc_annual"], br.warnings[0])
    return gross, br


def offer_table(db: Session, structure_id, gross: float, location_id: int | None) -> dict | None:
    """The salary annexure of an offer letter: earnings, gross, the employer's lines and the CTC."""
    s = db.get(SalaryStructure, int(structure_id)) if structure_id else None
    if s is None:
        return None
    br = compute(s.components or [], gross, ctx_for_location(db, location_id))
    return {"earnings": [x for x in br.lines if x["kind"] == "earning" and x["monthly"]],
            "employer": [x for x in br.lines if x["kind"] == "employer" and x["monthly"]],
            "gross": br.gross, "gross_annual": round(br.gross * 12, 2), "employer_total": br.employer_total,
            "ctc_monthly": br.ctc_monthly, "ctc_annual": br.ctc_annual, "structure": s.name}


# ─────────────────────────────────────────────────────────────── the calculator

def calculator(db: Session, data: dict) -> dict:
    """{structure_id | components, ctc_annual | gross, entity_id, state, regime, overrides} -> the breakup,
    take-home and warnings. Nothing is saved."""
    from app.models.org import LegalEntity
    from app.services import org_scope
    ent = db.get(LegalEntity, int(data["entity_id"])) if data.get("entity_id") else org_scope.default_entity(db)
    if ent is not None and ent.payroll_pack != "india":
        raise _err(["entity_id"], "The calculator is for Indian companies")
    from app.services.income_tax import REGIMES
    if data.get("regime") not in (None, "", *REGIMES):
        raise _err(["regime"], "The old or the new regime")
    if data.get("structure_id"):
        try:
            s = structure_for(db, int(data["structure_id"]))
        except HTTPException:
            raise _err(["structure_id"], "That structure was not found") from None
        comps = s.components or []
    else:
        comps = clean_components(data.get("components"))
    from app.services.india_compliance import state_name
    state, known_state = state_name(data.get("state"))
    ctx = ctx_for(db, None, entity=ent, state=state)
    ov =clean_overrides(comps, data.get("overrides"))
    ctc = _ctc_value(data.get("ctc_annual"))
    if ctc is not None:
        gross = gross_for_ctc(comps, ctc, ctx, ov)
    else:
        try:
            gross = round(float(data.get("gross") or 0), 2)
        except (TypeError, ValueError):
            raise _err(["gross"], "A number") from None
        if not math.isfinite(gross) or gross > 100_000_000:
            raise _err(["gross"], "At most 10,00,00,000 a month")
        if gross <= 0:
            raise _err(["ctc_annual"], "The CTC a year (or a monthly gross)")
    br = compute(comps, gross, ctx, ov)
    out = br.as_dict()
    out["take_home"] = take_home(db, br, ctx, data.get("regime") or "new")
    out["currency"] = ctx.currency
    out["asked_ctc"] = ctc
    out["state"] = state
    out["pf_ceiling"] = ctx.pf_ceiling or None                  # 39 SAL-11: the ceiling used (none: full basic)
    notes = list(out.get("warnings") or [])
    if not known_state:
        notes.append(f"Unknown state '{state}': professional tax and LWF are not worked out (use e.g. Maharashtra or MH)")
    if not any(x.get("kind") == "employer" and x.get("monthly") for x in out.get("lines") or []):
        notes.append("No employer contributions in these components: the whole CTC is gross")   # 39 SAL-10
    out["warnings"] = notes
    return out
