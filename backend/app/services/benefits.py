"""
Roadmap 28 M: benefits and group insurance.

  eligible / esi_covered / check_dependants      who a plan covers, and which family members it allows
  premium(plan, emp, deps, top_up)                the year's premium: each member (flat / by age band / per
                                                  thousand of the sum insured), GST, the employer / employee shares
  ask / cancel / approve / reject                 a person's change (joining, the window, a life event, leaving);
                                                  pay HR approves; enrolments end the day before a new one starts
  enrol_eligible / run_daily                      mandatory plans: everyone eligible enrolled; leavers ended
  renew                                           the next year's plan, its members carried over
  month_items / employer_monthly / fy_premium     payroll deduction, the CTC line, 80D (old regime)
  settlement_items                                a leaver's unused premium (recovered at once) refunded
  endorsement / endorsement_xlsx                  a month's additions and deletions for the insurer
  upload_cards / my_benefits                      the insurer's e-cards; the person's page
"""
from __future__ import annotations

import calendar
import hashlib
import math
import os
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.benefits import (CHANGE_REASONS, PLAN_KINDS, RELATIONS, BenefitCard, BenefitChange, BenefitEndorsement,
                                 BenefitEnrolment, BenefitPlan, Dependant)
from app.models.employee import Employee

MEMBER_TYPE = {"spouse": "spouse", "child": "child", "father": "parent", "mother": "parent",
               "father_in_law": "parent", "mother_in_law": "parent"}
DEFAULT_DEPENDANTS = {"spouse": True, "children": 2, "child_age": 25, "parents": "either"}
EVENTS = ("marriage", "birth", "adoption", "other")
LAYOUT = ["action", "employee_code", "employee_name", "member_name", "relation", "date_of_birth", "gender",
          "sum_insured", "date", "premium", "member_id"]
LAYOUT_HEADERS = {"action": "Addition / deletion", "employee_code": "Employee code", "employee_name": "Employee",
                  "member_name": "Member", "relation": "Relation", "date_of_birth": "Date of birth",
                  "gender": "Gender", "sum_insured": "Sum insured", "date": "From / to date",
                  "premium": "Premium (pro rata, with GST)", "member_id": "Member id"}


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _d(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def today_for(db: Session, emp: Employee | None = None) -> date:
    from app.services import location_service
    loc = location_service.location_for(db, emp) if emp is not None else None
    return location_service.now_in(loc.timezone if loc else location_service.FALLBACK_TIMEZONE).date()


def age_on(dob, on: date) -> int | None:
    dob = _d(dob)
    if dob is None:
        return None
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def plan_days(plan: BenefitPlan) -> int:
    return (plan.valid_to - plan.valid_from).days + 1


# ─────────────────────────────────────────────────────────────── plans

def _money(v, field: str, hi: float = 1_000_000_000) -> float:
    try:
        x = round(float(v), 2)
    except (TypeError, ValueError):
        raise _err([field], "An amount") from None
    if not math.isfinite(x) or x < 0:
        raise _err([field], "0 or more")
    if x > hi:
        raise _err([field], f"At most {hi:,.0f}")
    return x


def _int(v, loc: list, msg: str, lo: int = 0, hi: int = 10**9) -> int:
    try:
        x = int(v) if not isinstance(v, bool) else None
    except (TypeError, ValueError):
        x = None
    if x is None or not lo <= x <= hi:
        raise _err(loc, msg)
    return x


def clean_premium(data: dict) -> dict:
    """{mode: flat / age_band / per_thousand, flat: {self, spouse, child, parent}, bands: [{age_upto, amount}],
    rate (per thousand), gst (%), employer: {self, spouse, child, parent} (% each member's premium paid by
    the employer)}"""
    data = data or {}
    mode = data.get("mode") or "flat"
    if mode not in ("flat", "age_band", "per_thousand"):
        raise _err(["premium", "mode"], "Flat, by age band or per thousand of the sum insured")
    out = {"mode": mode, "gst": _money(data.get("gst", 18), "gst")}
    if out["gst"] > 50:
        raise _err(["premium", "gst"], "GST %, e.g. 18")
    if mode == "flat":
        out["flat"] = {t: _money((data.get("flat") or {}).get(t) or 0, f"flat.{t}") for t in ("self", "spouse", "child", "parent")}
    elif mode == "age_band":
        bands, tops = [], 0
        for b in data.get("bands") or []:
            up = b.get("age_upto")
            tops += up is None
            bands.append({"age_upto": None if up is None else _int(up, ["premium", "bands", "age_upto"], "An age, 0 to 120", 0, 120),
                          "amount": _money(b.get("amount"), "bands.amount")})
        if not bands or tops != 1:
            raise _err(["premium", "bands"], "Age bands, the last with no upper age")
        out["bands"] = sorted(bands, key=lambda b: 999 if b["age_upto"] is None else b["age_upto"])
    else:
        out["rate"] = _money(data.get("rate"), "rate")
    emp = data.get("employer") or {}
    out["employer"] = {}
    for t, default in (("self", 100), ("spouse", 100), ("child", 100), ("parent", 0)):
        v = _money(emp.get(t, default), f"employer.{t}")
        if v > 100:
            raise _err(["premium", "employer", t], "A % from 0 to 100")
        out["employer"][t] = v
    return out


def save_plan(db: Session, hr: Employee, data: dict, plan: BenefitPlan | None = None, request=None) -> BenefitPlan:
    new = plan is None
    plan = plan or BenefitPlan(created_by=hr.id)
    if new or "name" in data:
        name = str(data.get("name") or "").strip()[:120]
        if len(name) < 2:
            raise _err(["name"], "The plan's name")
        plan.name = name
    if new or "kind" in data:
        k = data.get("kind") or "health"
        if k not in PLAN_KINDS:
            raise _err(["kind"], ", ".join(PLAN_KINDS.values()))
        plan.kind = k
    for k in ("insurer", "policy_no", "tpa_name", "tpa_helpline", "claim_url"):
        if k in data:
            v = str(data.get(k) or "").strip()[:300] or None
            if k == "claim_url" and v and not re.match(r"^https?://", v):
                raise _err(["claim_url"], "A web address starting with https://")
            setattr(plan, k, v)
    for k in ("valid_from", "valid_to", "window_from", "window_to"):
        if k in data or (new and k in ("valid_from", "valid_to")):
            v = _d(data.get(k))
            if k in ("valid_from", "valid_to") and v is None:
                raise _err([k], "A date")
            setattr(plan, k, v)
    if plan.valid_to < plan.valid_from:
        raise _err(["valid_to"], "On or after the start")
    if (plan.window_from is None) != (plan.window_to is None) or (plan.window_from and plan.window_to < plan.window_from):
        raise _err(["window_to"], "The window's start and end (or neither)")
    if new or "cover_type" in data:
        ct = data.get("cover_type") or "individual"
        if ct not in ("individual", "floater", "ctc_multiple"):
            raise _err(["cover_type"], "Per person, family floater or a multiple of the CTC")
        plan.cover_type = ct
    if "sum_insured" in data:
        plan.sum_insured = _money(data["sum_insured"], "sum_insured") if data["sum_insured"] not in (None, "") else None
    if "ctc_multiple" in data:
        plan.ctc_multiple = _money(data["ctc_multiple"], "ctc_multiple") if data["ctc_multiple"] not in (None, "") else None
    for k in ("mandatory", "refund_on_exit", "is_active"):
        if k in data and data[k] is not None:
            setattr(plan, k, bool(data[k]))
    if new or "eligibility" in data:
        e = data.get("eligibility") or {}
        if not isinstance(e, dict):
            raise _err(["eligibility"], "Who the plan is for")
        plan.eligibility = {"employment_types": [str(x) for x in e.get("employment_types") or []],
                            "grade_ids": [_int(x, ["eligibility", "grade_ids"], "Pick the grades") for x in e.get("grade_ids") or []],
                            "location_ids": [_int(x, ["eligibility", "location_ids"], "Pick the sites") for x in e.get("location_ids") or []],
                            "after_probation": bool(e.get("after_probation", False)),
                            "exclude_esi": bool(e.get("exclude_esi", plan.kind == "health"))}
    if new or "dependants" in data:
        if not isinstance(data.get("dependants") or {}, dict):
            raise _err(["dependants"], "Who else is covered")
        dd = {**DEFAULT_DEPENDANTS, **(data.get("dependants") or {})}
        if plan.kind in ("life", "accident") and "dependants" not in data:
            dd = {"spouse": False, "children": 0, "child_age": 25, "parents": "none"}
        if dd["parents"] not in ("none", "either", "both"):
            raise _err(["dependants", "parents"], "None, parents or parents-in-law, or both")
        plan.dependants = {"spouse": bool(dd["spouse"]),
                           "children": _int(dd["children"], ["dependants", "children"], "0 to 10 children", 0, 10),
                           "child_age": _int(dd["child_age"], ["dependants", "child_age"], "An age, 0 to 40", 0, 40),
                           "parents": dd["parents"]}
    if new or "premium" in data:
        plan.premium = clean_premium(data.get("premium") or {})
    if "top_ups" in data:
        tops = []
        for t in data.get("top_ups") or []:
            code = re.sub(r"[^a-z0-9_]", "", str(t.get("code") or "").lower())[:20]
            if not code:
                raise _err(["top_ups"], "Each top-up needs a code")
            tops.append({"code": code, "label": str(t.get("label") or code)[:80],
                         "sum_insured": _money(t.get("sum_insured") or 0, "top_ups.sum_insured"),
                         "premium": _money(t.get("premium") or 0, "top_ups.premium")})
        plan.top_ups = tops or None
    if new or "recovery" in data:
        r = data.get("recovery") or "monthly"
        if r not in ("monthly", "once"):
            raise _err(["recovery"], "Monthly, or at once")
        plan.recovery = r
    for k, lo, hi in (("join_days", 0, 365), ("life_event_days", 0, 365)):
        if k in data and data[k] is not None:
            setattr(plan, k, _int(data[k], [k], f"{lo} to {hi} days", lo, hi))
    if "entity_id" in data or new:
        from app.services.org_scope import visible_entity_ids
        ids = visible_entity_ids(db)
        ent_id = data.get("entity_id") or None
        if ids is not None and (ent_id is None or int(ent_id) not in ids):
            raise _err(["entity_id"], "Choose your company")
        if "entity_id" in data:
            plan.entity_id = ent_id
    if "file_layout" in data:
        cols = [c for c in (data.get("file_layout") or []) if c in LAYOUT]
        plan.file_layout = cols or None
    if new:
        db.add(plan)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "benefit_plan_saved", hr.id, {"plan_id": plan.id, "name": plan.name, "new": new}, request=request,
               resource_type="benefits")
    return plan


def plan_view(db: Session, p: BenefitPlan) -> dict:
    members = (db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == p.id,
                                                 BenefitEnrolment.status == "active").count())
    t = date.today()
    return {"id": p.id, "entity_id": p.entity_id, "kind": p.kind, "kind_label": PLAN_KINDS.get(p.kind, p.kind),
            "name": p.name, "insurer": p.insurer, "policy_no": p.policy_no, "tpa_name": p.tpa_name,
            "tpa_helpline": p.tpa_helpline, "claim_url": p.claim_url, "valid_from": p.valid_from.isoformat(),
            "valid_to": p.valid_to.isoformat(), "cover_type": p.cover_type, "sum_insured": p.sum_insured,
            "ctc_multiple": p.ctc_multiple, "mandatory": p.mandatory, "eligibility": p.eligibility or {},
            "dependants": p.dependants or {}, "premium": p.premium or {}, "top_ups": p.top_ups or [],
            "recovery": p.recovery, "refund_on_exit": p.refund_on_exit, "join_days": p.join_days,
            "window_from": p.window_from.isoformat() if p.window_from else None,
            "window_to": p.window_to.isoformat() if p.window_to else None, "life_event_days": p.life_event_days,
            "file_layout": p.file_layout or LAYOUT, "is_active": p.is_active, "renewed_from_id": p.renewed_from_id,
            "members": members, "current": p.valid_from <= t <= p.valid_to,
            "version": p.updated_at.isoformat() if p.updated_at else None,
            "window_open": bool(p.window_from and p.window_from <= t <= p.window_to)}


# ─────────────────────────────────────────────────────────────── who and whom

def esi_covered(db: Session, emp: Employee) -> bool:
    """Covered by ESI: the last payslip had ESI, or (no payslip yet) the monthly pay is within the ESI limit."""
    from app.models.payroll import PayrollRecord
    last = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.run_kind == "regular")
            .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).first())
    if last is not None:
        return float(last.esi or 0) > 0
    from app.services import india_compliance, org_scope
    ent = org_scope.entity_of(db, emp)
    if not india_compliance.is_indian(ent):
        return False
    limit = float(india_compliance.rules_of(ent).get("esi_wage_limit") or 21000)
    pay = float(emp.monthly_salary or 0)
    return 0 < pay <= limit


def eligible(db: Session, plan: BenefitPlan, emp: Employee, on: date | None = None) -> str | None:
    """None if the plan covers this person, else why not."""
    from app.services import org_scope
    on = on or today_for(db, emp)
    if not plan.is_active:
        return "The plan is closed"
    if on > plan.valid_to or on < plan.valid_from - timedelta(days=60):     # ended, or more than 60 days ahead
        return "The plan is not running"
    if not emp.is_active:
        return "Not active"
    if getattr(emp, "agency_id", None):
        return "Contractors' staff are covered by their agency"
    if plan.entity_id:
        ent = org_scope.entity_of(db, emp)
        if ent is None or ent.id != plan.entity_id:
            return "Another company's plan"
    e = plan.eligibility or {}
    if e.get("employment_types") and (emp.employment_type or "") not in e["employment_types"]:
        return "Not for this employment type"
    if e.get("grade_ids") and emp.grade_id not in e["grade_ids"]:
        return "Not for this grade"
    if e.get("location_ids") and emp.location_id not in e["location_ids"]:
        return "Not for this site"
    if e.get("after_probation") and (emp.employment_status or "") == "probation":
        return "From confirmation"
    if e.get("exclude_esi") and esi_covered(db, emp):
        return "Covered by ESI"
    return None


def check_dependants(plan: BenefitPlan, deps: list[Dependant], on: date) -> None:
    rule = {**DEFAULT_DEPENDANTS, **(plan.dependants or {})}
    spouse = [d for d in deps if d.relation == "spouse"]
    children = [d for d in deps if d.relation == "child"]
    parents = [d for d in deps if d.relation in ("father", "mother")]
    in_laws = [d for d in deps if d.relation in ("father_in_law", "mother_in_law")]
    if spouse and not rule["spouse"]:
        raise _err(["dependant_ids"], "This plan does not cover a spouse")
    if len(spouse) > 1:
        raise _err(["dependant_ids"], "One spouse")
    if len(children) > rule["children"]:
        raise _err(["dependant_ids"], f"At most {rule['children']} children")
    for c in children:
        a = age_on(c.date_of_birth, on)
        if a is None:
            raise _err(["dependant_ids"], f"{c.name}: the date of birth is needed")
        if a > rule["child_age"]:
            raise _err(["dependant_ids"], f"{c.name}: children up to {rule['child_age']} years")
    if (parents or in_laws) and rule["parents"] == "none":
        raise _err(["dependant_ids"], "This plan does not cover parents")
    if parents and in_laws and rule["parents"] == "either":
        raise _err(["dependant_ids"], "Parents or parents-in-law, not both")
    if len(parents) > 2 or len(in_laws) > 2:
        raise _err(["dependant_ids"], "Two parents (or parents-in-law) at most")


def _deps(db: Session, emp: Employee, ids: list) -> list[Dependant]:
    ids = [int(i) for i in ids or []]
    rows = db.query(Dependant).filter(Dependant.id.in_(ids or [-1]), Dependant.employee_id == emp.id,
                                      Dependant.is_active == True).all()                         # noqa: E712
    if len(rows) != len(set(ids)):
        raise _err(["dependant_ids"], "Your own family members only")
    return rows


# ─────────────────────────────────────────────────────────────── the premium

def _member_amount(plan: BenefitPlan, mtype: str, age: int | None, sum_insured: float | None) -> float:
    p = plan.premium or {}
    mode = p.get("mode") or "flat"
    if mode == "flat":
        return float((p.get("flat") or {}).get(mtype) or 0)
    if mode == "age_band":
        a = age if age is not None else 0
        for b in p.get("bands") or []:
            if b["age_upto"] is None or a <= b["age_upto"]:
                return float(b["amount"])
        return 0.0
    return round(float(sum_insured or 0) / 1000 * float(p.get("rate") or 0), 2)


def sum_insured_for(db: Session, plan: BenefitPlan, emp: Employee) -> float | None:
    if plan.cover_type == "ctc_multiple":
        from app.services import salary_structure
        got = salary_structure.breakup_of(db, emp)
        ctc = got[0].ctc_annual if got is not None else float(emp.monthly_salary or 0) * 12
        return round(ctc * float(plan.ctc_multiple or 1), 2)
    return plan.sum_insured


def premium(db: Session, plan: BenefitPlan, emp: Employee, deps: list[Dependant], top_up: str | None = None) -> dict:
    """The year's premium (the plan's whole period): each member, GST, the employer's and the employee's
    shares (a top-up: the employee's in full)."""
    on = plan.valid_from
    gst = float((plan.premium or {}).get("gst", 18)) / 100
    share = (plan.premium or {}).get("employer") or {}
    si = sum_insured_for(db, plan, emp)
    members = []
    for who, mtype, name, dob, dep_id in [("self", "self", emp.name, getattr(emp, "date_of_birth", None), None)] + \
            [(d.relation, MEMBER_TYPE[d.relation], d.name, d.date_of_birth, d.id) for d in deps]:
        base = _member_amount(plan, mtype, age_on(dob, on), si)
        total = round(base * (1 + gst), 2)
        er = round(total * float(share.get(mtype, 100 if mtype != "parent" else 0)) / 100, 2)
        members.append({"dependant_id": dep_id, "name": name, "relation": who, "type": mtype,
                        "age": age_on(dob, on), "premium": base, "total": total, "employer": er,
                        "employee": round(total - er, 2)})
    top = None
    if top_up:
        top = next((t for t in plan.top_ups or [] if t["code"] == top_up), None)
        if top is None:
            raise _err(["top_up"], "Not one of this plan's top-ups")
    top_total = round(float(top["premium"]) * (1 + gst), 2) if top else 0.0
    base = round(sum(m["premium"] for m in members) + (float(top["premium"]) if top else 0), 2)
    total = round(sum(m["total"] for m in members) + top_total, 2)
    employer = round(sum(m["employer"] for m in members), 2)
    return {"members": members, "top_up": top, "top_up_total": top_total, "base": base,
            "gst": round(total - base, 2), "total": total, "employer": employer,
            "employee": round(total - employer, 2), "sum_insured": si}


def _end(e: BenefitEnrolment) -> date:
    """The last day an enrolment covers: its to-date, the plan's end, the person's last working day."""
    ends = [e.plan.valid_to]
    if e.to_date:
        ends.append(e.to_date)
    lwd = _d(getattr(e.employee, "last_working_day", None)) if e.employee is not None else None
    if lwd:
        ends.append(_cover_to(e, lwd))
    return min(ends)


def _cover_to(e: BenefitEnrolment, lwd: date) -> date:
    """69: a health plan runs on after the last day for some kinds of exit (Exit settings)."""
    from sqlalchemy.orm import object_session
    db = object_session(e)
    if db is None or (e.plan.kind or "") != "health" or e.employee is None:
        return lwd
    from app.services import exit_playbooks
    return exit_playbooks.cover_end(db, e.employee, lwd)


def _share(e: BenefitEnrolment, start: date, end: date, who: str = "employee") -> float:
    """The employer's / employee's premium for the days of [start, end] the enrolment covers."""
    a, b = max(start, e.from_date), min(end, _end(e))
    if b < a:
        return 0.0
    year = float(e.employee_year if who == "employee" else e.employer_year)
    return round(year * ((b - a).days + 1) / plan_days(e.plan), 2)


# ─────────────────────────────────────────────────────────────── asking and deciding

def _current(db: Session, emp_id: int, plan_id: int, on: date) -> BenefitEnrolment | None:
    for e in (db.query(BenefitEnrolment).filter(BenefitEnrolment.employee_id == emp_id,
                                                BenefitEnrolment.plan_id == plan_id,
                                                BenefitEnrolment.status == "active")
              .order_by(BenefitEnrolment.from_date.desc())):
        if e.from_date <= max(on, e.from_date) and (e.to_date is None or e.to_date >= on):
            return e
    return None


def _effective(db: Session, plan: BenefitPlan, emp: Employee, reason: str, data: dict, today: date) -> date:
    if reason == "joining":
        joined = _d(emp.join_date)
        if joined is None or today > joined + timedelta(days=plan.join_days):
            raise HTTPException(409, f"Joining changes are within {plan.join_days} days of joining")
        return max(joined, plan.valid_from)
    if reason == "window":
        if not (plan.window_from and plan.window_from <= today <= plan.window_to):
            raise HTTPException(409, "The enrolment window is not open")
        return max(today, plan.valid_from)
    if reason == "life_event":
        ev = data.get("event")
        when = _d(data.get("event_date"))
        if ev not in EVENTS or when is None:
            raise _err(["event"], "The event (marriage, birth, adoption, other) and its date")
        if when > today or today > when + timedelta(days=plan.life_event_days):
            raise HTTPException(409, f"Life events are within {plan.life_event_days} days")
        return max(when, plan.valid_from)
    if reason == "hr":
        return max(_d(data.get("effective")) or today, plan.valid_from)
    raise _err(["reason"], "Joining, the yearly window or a life event")


def ask(db: Session, emp: Employee, plan: BenefitPlan, data: dict, by: Employee | None = None,
        request=None) -> BenefitChange:
    today = today_for(db, emp)
    reason = data.get("reason") or "window"
    if reason not in CHANGE_REASONS or (reason == "hr" and by is None) or reason == "exit":
        raise _err(["reason"], "Joining, the yearly window or a life event")
    why = eligible(db, plan, emp, today)
    if why:
        raise HTTPException(409, f"Not covered by {plan.name}: {why}")
    action = data.get("action") or "enrol"
    if action not in ("enrol", "change", "leave"):
        raise _err(["action"], "Enrol, change or leave")
    if action == "leave" and plan.mandatory:
        raise HTTPException(409, "Everyone eligible is covered by this plan")
    effective = _effective(db, plan, emp, reason, data, today)
    deps = _deps(db, emp, data.get("dependant_ids")) if action != "leave" else []
    check_dependants(plan, deps, effective)
    top = data.get("top_up") or None
    preview = premium(db, plan, emp, deps, top) if action != "leave" else None
    if db.query(BenefitChange.id).filter(BenefitChange.employee_id == emp.id, BenefitChange.plan_id == plan.id,
                                         BenefitChange.status == "requested").first():
        raise HTTPException(409, "A change to this plan is waiting for HR: cancel it first")
    c = BenefitChange(employee_id=emp.id, plan_id=plan.id, action=action, reason=reason, event=data.get("event"),
                      event_date=_d(data.get("event_date")), effective=effective,
                      dependant_ids=[d.id for d in deps], top_up=top, document_id=data.get("document_id") or None,
                      preview=preview, note=(str(data.get("note") or "").strip()[:300]) or None)
    db.add(c)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "benefit_change_asked", (by or emp).id, {"change_id": c.id, "plan_id": plan.id, "action": action,
                                                           "reason": reason}, request=request, resource_type="benefits")
    if by is not None and by.id != emp.id:
        return approve(db, by, c, request)
    _tell_hr(db, emp, plan)
    return c


def _tell_hr(db: Session, emp: Employee, plan: BenefitPlan) -> None:
    try:
        from app.services.notification_service import notify
        from app.services.org_scope import hr_covering
        for hid in hr_covering(db, emp, "pay"):              # only pay HR of the person's company
            notify(db, hid, title="Benefits change asked", message=f"{emp.name}: {plan.name}",
                   category="payroll", link="/payroll?tab=benefits")
    except Exception:  # noqa: BLE001
        pass


def cancel(db: Session, emp: Employee, c: BenefitChange) -> BenefitChange:
    if c.employee_id != emp.id:
        raise HTTPException(404, "Change not found")
    if c.status != "requested":
        raise HTTPException(409, f"This change is {c.status}")
    c.status = "cancelled"
    db.commit()
    return c


def _apply(db: Session, c: BenefitChange) -> BenefitEnrolment | None:
    emp, plan = c.employee, c.plan
    old = _current(db, emp.id, plan.id, c.effective)
    if old is not None:
        if old.from_date >= c.effective:                  # replaced before it began
            old.status, old.to_date = "ended", old.from_date - timedelta(days=1)
        else:
            old.to_date = c.effective - timedelta(days=1)
    if c.action == "leave":
        return None
    deps = db.query(Dependant).filter(Dependant.id.in_(c.dependant_ids or [-1])).all()
    p = premium(db, plan, emp, deps, c.top_up)
    e = BenefitEnrolment(employee_id=emp.id, plan_id=plan.id, dependant_ids=[d.id for d in deps], top_up=c.top_up,
                         from_date=c.effective, status="active", premium=p, employer_year=p["employer"],
                         employee_year=p["employee"], change_id=c.id,
                         member_id=old.member_id if old is not None else None)
    db.add(e)
    return e


def approve(db: Session, hr: Employee, c: BenefitChange, request=None) -> BenefitChange:
    if c.status != "requested":
        raise HTTPException(409, f"This change is {c.status}")
    if c.employee_id == hr.id:
        raise HTTPException(403, "Another pay HR person decides your own benefits")
    deps = db.query(Dependant).filter(Dependant.id.in_(c.dependant_ids or [-1])).all()
    check_dependants(c.plan, deps, c.effective)
    _apply(db, c)
    c.status, c.decided_by, c.decided_at = "approved", hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "benefit_change_approved", hr.id, {"change_id": c.id}, request=request, resource_type="benefits")
    _tell(db, c, "approved")
    _hook(db, c)
    return c


def reject(db: Session, hr: Employee, c: BenefitChange, reason: str | None, request=None) -> BenefitChange:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err(["reason"], "Why it is not approved")
    if c.status != "requested":
        raise HTTPException(409, f"This change is {c.status}")
    if c.employee_id == hr.id:
        raise HTTPException(403, "Another pay HR person decides your own benefits")
    c.status, c.reject_reason, c.decided_by, c.decided_at = "rejected", reason[:300], hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "benefit_change_rejected", hr.id, {"change_id": c.id, "reason": reason[:300]}, request=request,
               resource_type="benefits")
    _tell(db, c, "rejected")
    _hook(db, c)
    return c


def _hook(db: Session, c: BenefitChange) -> None:
    """28 P: the change's webhook."""
    from app.services import webhooks
    e = c.employee
    webhooks.emit(db, "benefit.change_decided", {
        "change_id": c.id, "employee_id": c.employee_id, "employee_code": e.employee_code if e else None,
        "plan_id": c.plan_id, "plan": c.plan.name if c.plan else None, "action": c.action, "reason": c.reason,
        "status": c.status, "effective": c.effective.isoformat(), "members": len(c.dependant_ids or []) + 1,
        "reject_reason": c.reject_reason})


def _tell(db: Session, c: BenefitChange, what: str) -> None:
    try:
        from app.services.notification_service import notify
        text = f"Your change to {c.plan.name} is {what}" + (f": {c.reject_reason}" if c.reject_reason else ".")
        notify(db, c.employee_id, title=f"Benefits change {what}", message=text, category="payroll",
               link="/benefits")
    except Exception:  # noqa: BLE001
        pass


def enrol_eligible(db: Session, plan: BenefitPlan, today: date | None = None) -> int:
    """A mandatory plan: everyone eligible and not enrolled, on their own, from joining or the plan's start."""
    if not plan.mandatory or not plan.is_active:
        return 0
    today = today or date.today()
    if today > plan.valid_to:
        return 0
    n = 0
    for emp in db.query(Employee).filter(Employee.is_active == True):                           # noqa: E712
        if eligible(db, plan, emp, max(today, plan.valid_from)):
            continue
        if db.query(BenefitEnrolment.id).filter(BenefitEnrolment.employee_id == emp.id,
                                                BenefitEnrolment.plan_id == plan.id).first():
            continue
        start = max(_d(emp.join_date) or plan.valid_from, plan.valid_from)
        p = premium(db, plan, emp, [])
        db.add(BenefitEnrolment(employee_id=emp.id, plan_id=plan.id, dependant_ids=[], from_date=start,
                                status="active", premium=p, employer_year=p["employer"], employee_year=p["employee"]))
        n += 1
    db.commit()
    return n


def run_daily(db: Session, today: date | None = None) -> dict:
    """Mandatory plans enrol the eligible; leavers' enrolments end on their last working day."""
    today = today or date.today()
    enrolled = sum(enrol_eligible(db, p, today) for p in db.query(BenefitPlan).filter(BenefitPlan.is_active == True,  # noqa: E712
                                                                                   BenefitPlan.mandatory == True))   # noqa: E712
    ended = 0
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.status == "active"):
        lwd = _d(getattr(e.employee, "last_working_day", None)) if e.employee is not None else None
        end = _cover_to(e, lwd) if lwd else None
        if lwd and lwd < today and (e.to_date is None or e.to_date > end):
            e.to_date = end
            ended += 1
        if (e.to_date and e.to_date < today) or e.plan.valid_to < today:
            e.status = "ended"
    db.commit()
    return {"enrolled": enrolled, "ended": ended}


def renew(db: Session, hr: Employee, plan: BenefitPlan, data: dict, request=None) -> BenefitPlan:
    """The next period's plan (a copy, changed by `data`), with the members at the old plan's end carried over."""
    start = _d(data.get("valid_from")) or plan.valid_to + timedelta(days=1)
    end = _d(data.get("valid_to")) or date(start.year + 1, start.month, start.day) - timedelta(days=1)
    base = plan_view(db, plan)
    copy = {k: base[k] for k in ("kind", "name", "insurer", "policy_no", "tpa_name", "tpa_helpline", "claim_url",
                                 "cover_type", "sum_insured", "ctc_multiple", "mandatory", "eligibility", "dependants",
                                 "premium", "top_ups", "recovery", "refund_on_exit", "join_days", "life_event_days",
                                 "entity_id")}
    new = save_plan(db, hr, {**copy, "file_layout": plan.file_layout, **data, "valid_from": start, "valid_to": end,
                             "window_from": data.get("window_from"), "window_to": data.get("window_to")},
                    None, request)
    new.renewed_from_id = plan.id
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == plan.id):
        if e.employee is None or _end(e) < plan.valid_to:  # not covered on the old plan's last day
            continue
        if eligible(db, new, e.employee, start):
            continue
        deps = db.query(Dependant).filter(Dependant.id.in_(e.dependant_ids or [-1]), Dependant.is_active == True).all()  # noqa: E712
        try:
            check_dependants(new, deps, start)
        except HTTPException:
            deps = [d for d in deps if d.relation != "child"]   # a child over age drops off
        p = premium(db, new, e.employee, deps, e.top_up if any(t["code"] == e.top_up for t in new.top_ups or []) else None)
        db.add(BenefitEnrolment(employee_id=e.employee_id, plan_id=new.id, dependant_ids=[d.id for d in deps],
                                top_up=p["top_up"]["code"] if p["top_up"] else None, from_date=start, status="active",
                                premium=p, employer_year=p["employer"], employee_year=p["employee"],
                                member_id=e.member_id))
    db.commit()
    return new


# ─────────────────────────────────────────────────────────────── payroll, the CTC, tax, the settlement

def month_items(db: Session, emp_id: int, year: int, month: int) -> list[dict]:
    """The employee's premium share for the month: monthly (the days covered), or at once (the rest of the
    plan in the month the enrolment starts)."""
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    items = []
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.employee_id == emp_id):
        if e.employee_year <= 0 or e.plan is None:
            continue
        if e.plan.recovery == "once":
            if first <= e.from_date <= last and e.status != "ended":
                amt = _share(e, e.from_date, e.plan.valid_to)
            else:
                continue
        else:
            amt = _share(e, first, last)
        if amt > 0:
            items.append({"kind": "benefit", "label": f"{e.plan.name} (your share)", "amount": amt})
    return items


def employer_monthly(db: Session, emp: Employee, on: date | None = None) -> float:
    """The employer's premium a month (the year's / 12) of the plans covering the person on a day."""
    on = on or date.today()
    total = 0.0
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.employee_id == emp.id,
                                               BenefitEnrolment.status == "active"):
        if e.plan is not None and e.from_date <= on <= _end(e):
            total += float(e.employer_year or 0) * 365 / plan_days(e.plan) / 12
    return round(total, 2)


def employer_cost(db: Session, emp_id: int, year: int, month: int) -> float:
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    return round(sum(_share(e, first, last, "employer")
                     for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.employee_id == emp_id)
                     if e.plan is not None), 2)


def fy_premium(db: Session, emp: Employee, fy_start: int) -> dict:
    """80D (old regime): the employee's health premium share in the financial year: self and family, parents."""
    first, last = date(fy_start, 4, 1), date(fy_start + 1, 3, 31)
    out = {"self": 0.0, "parents": 0.0}
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.employee_id == emp.id):
        if e.plan is None or e.plan.kind != "health" or e.employee_year <= 0:
            continue
        share = _share(e, first, last) if e.plan.recovery == "monthly" else (
            _share(e, e.from_date, e.plan.valid_to) if first <= e.from_date <= last else 0.0)
        if not share:
            continue
        members = (e.premium or {}).get("members") or []
        emp_total = float(e.employee_year) or 1.0
        parents = sum(float(m["employee"]) for m in members if m["type"] == "parent")
        out["parents"] += share * parents / emp_total
        out["self"] += share * (emp_total - parents) / emp_total
    return {k: round(v, 2) for k, v in out.items()}


def settlement_items(db: Session, emp_id: int, lwd: date) -> list[dict]:
    """A leaver's premium recovered at once for days after the last working day, refunded (per plan)."""
    items = []
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.employee_id == emp_id):
        p = e.plan
        if p is None or p.recovery != "once" or not p.refund_on_exit or e.from_date > lwd:
            continue
        end = min(e.to_date or p.valid_to, p.valid_to)
        if end <= lwd:
            continue
        unused = round(float(e.employee_year) * (end - lwd).days / plan_days(p), 2)
        if unused > 0:
            items.append({"code": f"benefit:{e.id}", "label": f"{p.name}: premium refund",
                          "amount": unused, "detail": f"{(end - lwd).days} day(s) after the last working day"})
    return items


# ─────────────────────────────────────────────────────────────── the insurer's files

def _members_of(e: BenefitEnrolment) -> dict:
    return {(m.get("dependant_id") or 0): m for m in (e.premium or {}).get("members") or []}


def endorsement(db: Session, plan: BenefitPlan, year: int, month: int) -> dict:
    """Additions (a member's cover starting in the month) and deletions (ending in it), each with the
    pro-rata premium (with GST) to the plan's end."""
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    by_member: dict[tuple, list] = {}
    rows_e = db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == plan.id).all()
    for e in rows_e:
        end = _end(e)
        if end < e.from_date:
            continue
        for key, m in _members_of(e).items():
            by_member.setdefault((e.employee_id, key), []).append((e.from_date, end, m, e))
    rows, add, dele, prem = [], 0, 0, 0.0
    days = plan_days(plan)
    deps = {d.id: d for d in db.query(Dependant).filter(Dependant.id.in_(
        [k[1] for k in by_member if k[1]] or [-1]))}
    for (emp_id, key), spans in by_member.items():
        spans.sort(key=lambda s: s[0])
        merged = []
        for s in spans:
            if merged and s[0] <= merged[-1][1] + timedelta(days=1):
                merged[-1] = (merged[-1][0], max(merged[-1][1], s[1]), s[2], s[3])
            else:
                merged.append(s)
        for start, end, m, e in merged:
            emp = e.employee
            dep = deps.get(key) if key else None
            base = {"employee_code": emp.employee_code if emp else "", "employee_name": emp.name if emp else "",
                    "member_name": m.get("name"), "relation": RELATIONS.get(m.get("relation"), "Self"),
                    "date_of_birth": (_d(dep.date_of_birth).isoformat() if dep and dep.date_of_birth else
                                      (_d(emp.date_of_birth).isoformat() if not key and emp and emp.date_of_birth else "")),
                    "gender": (dep.gender if dep else getattr(emp, "gender", None)) or "",
                    "sum_insured": (e.premium or {}).get("sum_insured") or plan.sum_insured or "",
                    "member_id": e.member_id or ""}
            if first <= start <= last and start > plan.valid_from:     # the policy's first members: the member list
                amt = round(float(m["total"]) * ((plan.valid_to - start).days + 1) / days, 2)
                rows.append({**base, "action": "Addition", "date": start.isoformat(), "premium": amt})
                add += 1
                prem += amt
            if first <= end <= last and end < plan.valid_to:
                amt = round(float(m["total"]) * (plan.valid_to - end).days / days, 2)
                rows.append({**base, "action": "Deletion", "date": end.isoformat(), "premium": -amt})
                dele += 1
                prem -= amt
    rows.sort(key=lambda r: (r["action"], r["employee_code"] or "", r["member_name"] or ""))
    return {"plan_id": plan.id, "year": year, "month": month, "rows": rows, "additions": add, "deletions": dele,
            "premium": round(prem, 2)}


def save_endorsement(db: Session, hr: Employee, plan: BenefitPlan, year: int, month: int, sent: bool) -> BenefitEndorsement:
    data = endorsement(db, plan, year, month)
    row = (db.query(BenefitEndorsement).filter(BenefitEndorsement.plan_id == plan.id, BenefitEndorsement.year == year,
                                               BenefitEndorsement.month == month).first())
    if row is None:
        row = BenefitEndorsement(plan_id=plan.id, year=year, month=month)
        db.add(row)
    row.rows, row.additions, row.deletions, row.premium = data["rows"], data["additions"], data["deletions"], data["premium"]
    if sent:
        row.sent_at, row.sent_by = datetime.utcnow(), hr.id
    db.commit()
    return row


def endorsement_xlsx(db: Session, plan: BenefitPlan, year: int, month: int) -> bytes:
    from app.services import excel
    data = endorsement(db, plan, year, month)
    cols = plan.file_layout or LAYOUT
    book = excel.Book()
    book.sheet("Endorsements", [LAYOUT_HEADERS[c] for c in cols], [[r.get(c, "") for c in cols] for r in data["rows"]],
               note=f"{plan.name} ({plan.policy_no or 'policy'}): additions and deletions, "
                    f"{calendar.month_name[month]} {year}")
    return book.bytes()


def members_xlsx(db: Session, plan: BenefitPlan, on: date | None = None) -> bytes:
    """The full member list on a day (for the policy's start, or the insurer's check)."""
    from app.services import excel
    on = on or max(plan.valid_from, min(date.today(), plan.valid_to))
    rows = []
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == plan.id):
        if not (e.from_date <= on <= _end(e)):
            continue
        for key, m in _members_of(e).items():
            rows.append([e.employee.employee_code if e.employee else "", e.employee.name if e.employee else "",
                         m.get("name"), RELATIONS.get(m.get("relation"), "Self"), m.get("age"),
                         (e.premium or {}).get("sum_insured") or plan.sum_insured or "", e.from_date.isoformat(),
                         m.get("total"), m.get("employer"), m.get("employee"), e.member_id or ""])
    book = excel.Book()
    book.sheet("Members", ["Employee code", "Employee", "Member", "Relation", "Age", "Sum insured", "From",
                           "Premium (with GST)", "Employer", "Employee", "Member id"], rows,
               note=f"{plan.name}: members on {on:%d %b %Y}")
    return book.bytes()


def cards_dir() -> str:
    from app.routers.employees import EMPLOYEE_DOCS_DIR
    d = os.path.join(EMPLOYEE_DOCS_DIR, "_benefit_cards")
    os.makedirs(d, exist_ok=True)
    return d


def upload_cards(db: Session, hr: Employee, plan: BenefitPlan, file_name: str, data: bytes, request=None) -> dict:
    """The insurer's e-cards (a zip or a PDF), matched by the employee code or member id in each file name."""
    from app.services.tds_certificates import pdfs_in
    enrolled = {e.employee_id: e for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == plan.id)}
    by_code = {}
    for e in enrolled.values():
        if e.employee is not None and e.employee.employee_code:
            by_code[e.employee.employee_code.upper()] = e.employee_id
        if e.member_id:
            by_code[e.member_id.upper()] = e.employee_id
    matched, unmatched, skipped = 0, 0, []
    known = {c.sha256 for c in db.query(BenefitCard.sha256).filter(BenefitCard.plan_id == plan.id)}
    for name, raw in pdfs_in(file_name, data):
        sha = hashlib.sha256(raw).hexdigest()
        if sha in known:
            skipped.append(name)
            continue
        known.add(sha)
        tokens = [t for t in re.split(r"[^A-Za-z0-9\-]+", os.path.splitext(name)[0].upper()) if t]
        emp_id = next((by_code[t] for t in tokens if t in by_code), None)
        path = os.path.join(cards_dir(), f"{plan.id}_{sha[:16]}.pdf")
        from app.services import filestore            # 28 O: encrypted at rest
        filestore.write(path, raw)
        if emp_id:
            for old in db.query(BenefitCard).filter(BenefitCard.plan_id == plan.id, BenefitCard.employee_id == emp_id,
                                                    BenefitCard.status == "current"):
                old.status = "replaced"
            matched += 1
        else:
            unmatched += 1
        db.add(BenefitCard(plan_id=plan.id, employee_id=emp_id, file_name=name[:200], file_path=path, sha256=sha,
                           key_in_name=next((t for t in tokens if t in by_code), None), uploaded_by=hr.id))
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "benefit_cards_uploaded", hr.id, {"plan_id": plan.id, "matched": matched, "unmatched": unmatched},
               request=request, resource_type="benefits")
    return {"matched": matched, "unmatched": unmatched, "skipped_same_file": skipped}


# ─────────────────────────────────────────────────────────────── views

def dependant_view(d: Dependant, on: date | None = None) -> dict:
    return {"id": d.id, "name": d.name, "relation": d.relation, "relation_label": RELATIONS.get(d.relation, d.relation),
            "date_of_birth": d.date_of_birth.isoformat() if d.date_of_birth else None,
            "age": age_on(d.date_of_birth, on or date.today()), "gender": d.gender, "document_id": d.document_id,
            "is_active": d.is_active}


ONE_EACH = ("father", "mother", "father_in_law", "mother_in_law")


def _same_person(a: Dependant, name: str, dob) -> bool:
    same = " ".join((a.name or "").split()).casefold() == " ".join((name or "").split()).casefold()
    return same and a.date_of_birth == dob


def _no_repeat(db: Session, emp_id: int, d: Dependant) -> None:
    """42: the same person twice, or a second father, mother or in-law, is a 409."""
    others = db.query(Dependant).filter(Dependant.employee_id == emp_id, Dependant.is_active == True,  # noqa: E712
                                        Dependant.id != (d.id or 0)).all()
    if any(_same_person(o, d.name, d.date_of_birth) for o in others):
        raise HTTPException(409, f"{d.name} is listed already")
    if d.relation in ONE_EACH and any(o.relation == d.relation for o in others):
        raise HTTPException(409, f"A {RELATIONS[d.relation].lower()} is listed already")


def save_dependant(db: Session, emp: Employee, data: dict, d: Dependant | None = None) -> Dependant:
    new = d is None
    d = d or Dependant(employee_id=emp.id)
    if new or "name" in data:
        name = " ".join(str(data.get("name") or "").split())[:120]
        if len(name) < 2:
            raise _err(["name"], "Their name")
        from app.schemas.employee import check_person_name
        try:
            check_person_name(name)                        # 42: no < > or a formula, as for an employee
        except ValueError as e:
            raise _err(["name"], str(e)) from None
        d.name = name
    if new or "relation" in data:
        if data.get("relation") not in RELATIONS:
            raise _err(["relation"], ", ".join(RELATIONS.values()))
        d.relation = data["relation"]
    if "date_of_birth" in data:
        dob = _d(data.get("date_of_birth"))
        if dob and dob > date.today():
            raise _err(["date_of_birth"], "Not in the future")
        d.date_of_birth = dob
    if "gender" in data:
        d.gender = data.get("gender") if data.get("gender") in ("female", "male", "other") else None
    if "document_id" in data:
        if data.get("document_id"):
            from app.models.document import Document
            doc = db.get(Document, int(data["document_id"]))
            if doc is None or doc.employee_id != emp.id:
                raise _err(["document_id"], "One of your documents")
        d.document_id = data.get("document_id") or None
    if "is_active" in data and data["is_active"] is not None:
        d.is_active = bool(data["is_active"])
    if d.is_active is not False and d.relation == "spouse" and db.query(Dependant.id).filter(
            Dependant.employee_id == emp.id, Dependant.relation == "spouse", Dependant.is_active == True,  # noqa: E712
            Dependant.id != (d.id or 0)).first():
        raise _err(["relation"], "You have a spouse listed already")
    if d.is_active is not False:
        _no_repeat(db, emp.id, d)
    if d.relation == "child" and d.date_of_birth and (age_on(d.date_of_birth, date.today()) or 0) > DEFAULT_DEPENDANTS["child_age"]:
        raise _err(["date_of_birth"], f"Children up to {DEFAULT_DEPENDANTS['child_age']} years")
    if new:
        db.add(d)
    db.commit()
    return d


def enrolment_view(db: Session, e: BenefitEnrolment) -> dict:
    p = e.plan
    return {"id": e.id, "plan_id": e.plan_id, "plan": p.name if p else None, "kind": p.kind if p else None,
            "employee_id": e.employee_id, "name": e.employee.name if e.employee else None,
            "code": e.employee.employee_code if e.employee else None,
            "department": e.employee.department if e.employee else None,
            "from_date": e.from_date.isoformat(), "to_date": _end(e).isoformat(), "status": e.status,
            "members": (e.premium or {}).get("members") or [], "top_up": e.top_up,
            "sum_insured": (e.premium or {}).get("sum_insured"), "total": (e.premium or {}).get("total"),
            "employer_year": e.employer_year, "employee_year": e.employee_year, "member_id": e.member_id}


def change_view(c: BenefitChange) -> dict:
    return {"id": c.id, "employee_id": c.employee_id, "name": c.employee.name if c.employee else None,
            "plan_id": c.plan_id, "plan": c.plan.name if c.plan else None, "action": c.action, "reason": c.reason,
            "event": c.event, "event_date": c.event_date.isoformat() if c.event_date else None,
            "effective": c.effective.isoformat(), "dependant_ids": c.dependant_ids or [], "top_up": c.top_up,
            "document_id": c.document_id, "preview": c.preview, "status": c.status,
            "decided_at": c.decided_at.isoformat() if c.decided_at else None, "reject_reason": c.reject_reason,
            "note": c.note, "created_at": c.created_at.isoformat()}


def my_benefits(db: Session, emp: Employee) -> dict:
    today = today_for(db, emp)
    plans = []
    for p in db.query(BenefitPlan).filter(BenefitPlan.is_active == True, BenefitPlan.valid_to >= today):  # noqa: E712
        why = eligible(db, p, emp, today)
        e = _current(db, emp.id, p.id, max(today, p.valid_from))
        if why and e is None:
            continue
        joined = _d(emp.join_date)
        card = (db.query(BenefitCard).filter(BenefitCard.plan_id == p.id, BenefitCard.employee_id == emp.id,
                                             BenefitCard.status == "current").order_by(BenefitCard.uploaded_at.desc()).first())
        plans.append({**{k: v for k, v in plan_view(db, p).items() if k not in ("eligibility", "file_layout", "members")},
                      "enrolment": enrolment_view(db, e) if e is not None else None, "card_id": card.id if card else None,
                      "can_join": bool(joined and today <= joined + timedelta(days=p.join_days)),
                      "can_change": bool(p.window_from and p.window_from <= today <= p.window_to),
                      "eligible": why is None, "why_not": why})
    changes = (db.query(BenefitChange).filter(BenefitChange.employee_id == emp.id)
               .order_by(BenefitChange.created_at.desc()).limit(30).all())
    deps = db.query(Dependant).filter(Dependant.employee_id == emp.id).order_by(Dependant.id).all()
    return {"plans": plans, "changes": [change_view(c) for c in changes],
            "dependants": [dependant_view(d, today) for d in deps], "events": EVENTS, "relations": RELATIONS}


def preview(db: Session, emp: Employee, plan: BenefitPlan, dependant_ids: list, top_up: str | None) -> dict:
    deps = _deps(db, emp, dependant_ids)
    check_dependants(plan, deps, max(today_for(db, emp), plan.valid_from))
    return premium(db, plan, emp, deps, top_up)


def from_preboarding(db: Session, emp: Employee, nominees: list[dict]) -> int:
    """Family members from pre-boarding's nominees (relation words matched), if the person has none yet."""
    if db.query(Dependant.id).filter(Dependant.employee_id == emp.id).first():
        return 0
    words = {"wife": "spouse", "husband": "spouse", "spouse": "spouse", "son": "child", "daughter": "child",
             "child": "child", "father": "father", "mother": "mother", "father-in-law": "father_in_law",
             "mother-in-law": "mother_in_law"}
    n, added = 0, []
    for r in nominees or []:
        rel = words.get(str(r.get("relation") or "").strip().lower())
        if rel and r.get("name"):
            d = Dependant(employee_id=emp.id, name=str(r["name"])[:120], relation=rel, date_of_birth=_d(r.get("dob")))
            if any(_same_person(a, d.name, d.date_of_birth) or (rel in ONE_EACH + ("spouse",) and a.relation == rel)
                   for a in added):
                continue                                  # 42: the same rules as the form
            db.add(d)
            added.append(d)
            n += 1
    if n:
        db.commit()
    return n
