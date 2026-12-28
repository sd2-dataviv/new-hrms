"""
Phase 5 (ONB-06): Payroll checks a new employee's pay, bank and IDs before payroll pays them.

  settings_of / save_settings     the companies where it is on, with the day it was turned on (off by default)
  open_for / open_many / ensure   a check for a new record (hire, Add Employee, import); the payroll run catches the
                                  rest (SSO, self sign-up, SCIM, a camera) who joined after the switch
  blocks_pay                      while a check is open, pay is held on every path money leaves
  approve / return_ / resubmit    another pay HR person decides: never a maker, never the person
  listing / view / inbox_items    the New Hires tab and the Inbox
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.payroll import PayrollRecord
from app.models.payroll_check import OPEN, PayrollCheck

SETTINGS_KEY = "payroll_check"
SOURCE_LABELS = {"hire": "Hired", "add": "Added", "import": "Imported", "payroll": "Found at the payroll run"}
WAITING = "Waiting for Payroll's new-hire check"
REVEALABLE = ("bank_account", "iban", "pan", "uan")      # masked in the list; Show gives them in full, logged


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _person(db: Session, employee_id: int) -> Employee | None:
    return db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == employee_id).first()


def _audit(db: Session, action: str, by: int | None, chk: PayrollCheck, extra: dict | None = None,
           request=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, {"check_id": chk.id, "employee_id": chk.employee_id, "source": chk.source,
                                "status": chk.status, **(extra or {})},
               request=request, resource_type="employee", resource_id=chk.employee_id)


# ─────────────────────────────────────────────────────────────── settings

def settings_of(db: Session) -> dict[int, str]:
    """{entity_id: "YYYY-MM-DD" (the day it was turned on)}."""
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {int(k): str(v) for k, v in (saved.get("entities") or {}).items()}


def on_since(db: Session, entity_id: int | None) -> date | None:
    v = settings_of(db).get(int(entity_id)) if entity_id else None
    return date.fromisoformat(v) if v else None


def can_decide(user, approving: bool = True) -> bool:
    """A pay HR person who may decide a check (approving releases pay: the approve switch for a custom role)."""
    from app.core.permissions import area_level, has_switch, hr_area_allowed, hr_role_of
    if getattr(user, "role", None) != "admin" or not hr_area_allowed(user, "pay"):
        return False
    r = hr_role_of(user)
    if r == "auditor":
        return False
    if r == "custom":
        return area_level(user, "payroll") == "change" and (not approving or has_switch(user, "approve"))
    return True


def approvers(db: Session, entity_id: int) -> list[int]:
    """The active pay HR people who cover this company and may approve."""
    from app.models.location import Location
    from app.services import org_scope
    loc = (db.query(Location).execution_options(skip_scope=True)
           .filter(Location.entity_id == entity_id, Location.is_active == True).first())  # noqa: E712
    if loc is None:
        return []
    ids = org_scope.hr_covering(db, SimpleNamespace(id=0, location=loc, division_id=None), "pay")
    people = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or [-1])).all()
    return sorted(p.id for p in people if can_decide(p))


def settings_view(db: Session) -> dict:
    from app.models.org import LegalEntity
    on = settings_of(db)
    rows = db.query(LegalEntity).filter(LegalEntity.is_active == True).order_by(LegalEntity.name).all()  # noqa: E712
    return {"entities": [{"id": e.id, "name": e.name, "on": e.id in on, "on_since": on.get(e.id),
                          "approvers": len(approvers(db, e.id))} for e in rows]}


def save_settings(db: Session, hr: Employee, entity_ids: list[int], request=None) -> dict:
    from app.models.org import LegalEntity
    from app.services import org_scope
    want = {int(i) for i in entity_ids or []}
    scope = org_scope.current(db)
    mine = None if scope is None else set(scope.entity_ids)
    if mine is not None and want - mine:
        raise HTTPException(403, "Group HR turns this on for companies outside the ones you manage")
    known = {e.id: e.name for e in db.query(LegalEntity).execution_options(skip_scope=True)
             .filter(LegalEntity.id.in_(want or [-1]))}
    if want - set(known):
        raise _err(["entity_ids"], "Pick companies of this organisation")
    before = settings_of(db)
    after = {k: v for k, v in before.items() if k in want or (mine is not None and k not in mine)}
    for eid in sorted(want - set(before)):
        if len(approvers(db, eid)) < 2:
            raise AppError(409, f"Needs two pay HR people for {known[eid]}: one enters or checks the details, "
                                "another approves them", code="payroll_check_needs_two")
        after[eid] = date.today().isoformat()
    row = db.get(AppSetting, SETTINGS_KEY)
    value = json.dumps({"entities": {str(k): v for k, v in sorted(after.items())}})
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=value))
    else:
        row.value = value
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payroll_check_settings_changed", hr.id, {"before": before, "after": after}, request=request,
               resource_type="settings")
    return settings_view(db)


# ─────────────────────────────────────────────────────────────── opening a check

def _open_check(db: Session, employee_id: int) -> PayrollCheck | None:
    return (db.query(PayrollCheck).execution_options(skip_scope=True)
            .filter(PayrollCheck.employee_id == employee_id, PayrollCheck.status.in_(OPEN)).first())


def blocks_pay(db: Session, employee_id: int) -> bool:
    """True while a check is open (pending or returned): the person's pay waits."""
    return (db.query(PayrollCheck.id).execution_options(skip_scope=True)
            .filter(PayrollCheck.employee_id == employee_id, PayrollCheck.status.in_(OPEN)).first()) is not None


def _hold_drafts(db: Session, emp: Employee) -> None:
    """Payslips already computed from the joining month (not final) are marked held, as a hold does."""
    start = (emp.join_date.year * 12 + emp.join_date.month) if emp.join_date else 0
    for r in db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.run_kind == "regular",
                                            PayrollRecord.status != "final", PayrollRecord.payment_status.is_(None)):
        if r.year * 12 + r.month >= start:
            r.payment_status = "held"


def _new(db: Session, emp: Employee, entity_id: int, source: str, makers, candidate_id: int | None) -> PayrollCheck:
    chk = PayrollCheck(employee_id=emp.id, candidate_id=candidate_id, entity_id=entity_id, source=source,
                       status="pending", makers=sorted({int(m) for m in makers if m}))
    db.add(chk)
    db.flush()
    _hold_drafts(db, emp)
    return chk


def open_for(db: Session, emp: Employee, source: str, makers=(), candidate=None, audit_by: int | None = None,
             request=None, audit: bool = True) -> PayrollCheck | None:
    """A check for a new record when its company has the check on; an open one only gains makers."""
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    if ent is None or on_since(db, ent.id) is None:
        return None
    chk = _open_check(db, emp.id)
    if chk is not None:
        chk.makers = sorted(set(chk.makers or []) | {int(m) for m in makers if m})
        return chk
    chk = _new(db, emp, ent.id, source, makers, candidate.id if candidate is not None else None)
    if audit:
        _audit(db, "payroll_check_opened", audit_by, chk, request=request)
    return chk


def open_many(db: Session, employee_ids: list[int], source: str, makers=()) -> int:
    """Checks for an import's new rows, inside its transaction (no commit, no audit row each)."""
    n = 0
    for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(employee_ids or [-1])):
        if open_for(db, e, source, makers, audit=False) is not None:
            n += 1
    return n


def ensure(db: Session, emp: Employee) -> PayrollCheck | None:
    """The payroll run's catch-all: someone with no check who joined on or after the day it was turned on."""
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    since = on_since(db, ent.id) if ent is not None else None
    if since is None or emp.join_date is None or emp.join_date.date() < since:
        return None
    if db.query(PayrollCheck.id).execution_options(skip_scope=True).filter(PayrollCheck.employee_id == emp.id).first():
        return None
    return _new(db, emp, ent.id, "payroll", (), None)


# ─────────────────────────────────────────────────────────────── deciding

def _check_decider(hr: Employee, chk: PayrollCheck, approving: bool) -> None:
    if not can_decide(hr, approving):
        raise HTTPException(403, "A pay HR person with the approve right decides this" if approving
                            else "A pay HR person decides this")
    if hr.id == chk.employee_id:
        raise HTTPException(403, "Another pay HR person decides your own record")
    if hr.id in (chk.makers or []):
        raise AppError(403, "You entered or checked this person's details: another pay HR person decides",
                       code="maker_cannot_approve")


def _hash(*values) -> str | None:
    text = "|".join(str(v or "").replace(" ", "").upper() for v in values)
    return hashlib.sha256(text.encode()).hexdigest() if text.strip("|") else None


def _last4(v) -> str | None:
    s = str(v or "").strip()
    return s[-4:] if s else None


def snapshot(db: Session, emp: Employee) -> dict:
    """What was approved: amounts and bank names in full, account numbers and ids only as a hash and the last 4."""
    from app.models.compliance import EmployeeStatutory
    s = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
    out = {"pay_basis": emp.pay_basis or "monthly", "monthly_salary": emp.monthly_salary, "pay_rate": emp.pay_rate}
    if s is not None:
        out.update(payment_mode=s.payment_mode, bank_name=s.bank_name, bank_ifsc=s.bank_ifsc,
                   bank_hash=_hash(s.bank_account, s.bank_ifsc), bank_last4=_last4(s.bank_account),
                   iban_hash=_hash(s.iban), iban_last4=_last4(s.iban), pan_last4=_last4(s.pan),
                   uan_last4=_last4(s.uan))
    return out


def _release(db: Session, employee_id: int) -> int:
    """The person's held payslips that no open hold covers: drafts back to normal, final ones to the released file."""
    from app.services import salary_holds
    holds = salary_holds._open(db, employee_id, "hold")
    now, n = datetime.utcnow(), 0
    for r in db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.run_kind == "regular",
                                            PayrollRecord.payment_status == "held"):
        if any(salary_holds.covers(h, r.year, r.month) for h in holds):
            continue
        if r.status == "final":
            r.payment_status, r.released_at = "released", now
        else:
            r.payment_status = None
        n += 1
    return n


def _tell_makers(db: Session, chk: PayrollCheck, title: str, message: str, link: str) -> None:
    from app.services import org_scope
    from app.services.notification_service import notify
    emp = _person(db, chk.employee_id)
    ids = [m for m in (chk.makers or []) if m != chk.decided_by] or org_scope.hr_covering(db, emp)
    for uid in ids:
        notify(db, uid, title=title, message=message, category="payroll", link=link, commit=False)
    db.commit()


def approve(db: Session, hr: Employee, chk: PayrollCheck, note: str | None = None, request=None) -> PayrollCheck:
    if chk.status != "pending":
        raise HTTPException(409, f"This check is {chk.status}")
    _check_decider(hr, chk, approving=True)
    emp = _person(db, chk.employee_id)
    chk.snapshot = snapshot(db, emp)
    chk.status, chk.decided_by, chk.decided_at = "approved", hr.id, datetime.utcnow()
    chk.note = (note or "").strip()[:500] or None
    released = _release(db, emp.id)
    db.commit()
    _tell_makers(db, chk, "Payroll approved a new hire",
                 f"{emp.name}: pay, bank and IDs approved. Held pay goes in the next files.", f"/employees/{emp.id}")
    _audit(db, "payroll_check_approved", hr.id, chk, {"released_payslips": released}, request)
    return chk


def return_(db: Session, hr: Employee, chk: PayrollCheck, reason: str, request=None) -> PayrollCheck:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err(["reason"], "Say what to fix")
    if chk.status != "pending":
        raise HTTPException(409, f"This check is {chk.status}")
    _check_decider(hr, chk, approving=False)
    emp = _person(db, chk.employee_id)
    chk.status, chk.note, chk.decided_by, chk.decided_at = "returned", reason[:500], hr.id, datetime.utcnow()
    db.commit()
    _tell_makers(db, chk, "Payroll returned a new hire", f"{emp.name}: {reason[:300]}", f"/employees/{emp.id}")
    from app.services.notification_service import notify
    notify(db, emp.id, title="Please check your bank and ID details",
           message="Payroll could not confirm your bank or ID details yet. Open My Profile, check them and send a "
                   "change if something is wrong.", category="payroll", link="/my-profile",
           event="payroll_details_check", params={})
    _audit(db, "payroll_check_returned", hr.id, chk, {"reason": reason[:300]}, request)
    return chk


def resubmit(db: Session, hr: Employee, chk: PayrollCheck, request=None) -> PayrollCheck:
    """HR fixed the details: back to Payroll; whoever sends it again cannot approve it."""
    if chk.status != "returned":
        raise HTTPException(409, f"This check is {chk.status}")
    if hr.id == chk.employee_id:
        raise HTTPException(403, "Another HR person sends your own record to Payroll")
    chk.status, chk.decided_by, chk.decided_at = "pending", None, None
    chk.makers = sorted(set(chk.makers or []) | {hr.id})
    db.commit()
    _audit(db, "payroll_check_resubmitted", hr.id, chk, request=request)
    return chk


def approve_many(db: Session, hr: Employee, ids: list[int], request=None) -> dict:
    from starlette.exceptions import HTTPException as AnyHttpError     # AppError included
    done, refused = [], []
    for cid in ids[:500]:
        chk = db.get(PayrollCheck, int(cid))
        if chk is None:
            refused.append({"id": cid, "why": "Not found"})
            continue
        try:
            approve(db, hr, chk, request=request)
            done.append(chk.id)
        except AnyHttpError as e:
            db.rollback()
            refused.append({"id": cid, "why": str(e.detail)})
    return {"approved": done, "refused": refused}


# ─────────────────────────────────────────────────────────────── views

def view(db: Session, chk: PayrollCheck, viewer: Employee, names: dict | None = None) -> dict:
    from app.models.compliance import EmployeeStatutory
    from app.models.org import LegalEntity
    from app.services import field_security
    names = names or {}
    emp = _person(db, chk.employee_id)
    s = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == chk.employee_id).first()
    ent = db.get(LegalEntity, chk.entity_id) if chk.entity_id else None
    data = {"monthly_salary": emp.monthly_salary if emp else None, "pay_rate": emp.pay_rate if emp else None,
            "bank_account": s.bank_account if s else None, "bank_ifsc": s.bank_ifsc if s else None,
            "iban": s.iban if s else None, "pan": s.pan if s else None, "uan": s.uan if s else None}
    raw = dict(data)
    # the ID and account numbers masked for everyone, as on the profile (§72); Payroll checks them with Show
    data = field_security.mask_ids(viewer, chk.employee_id, field_security.apply(db, viewer, chk.employee_id, data))
    approving = chk.status == "pending"
    return {"id": chk.id, "status": chk.status, "source": chk.source, "source_label": SOURCE_LABELS.get(chk.source),
            "employee": {"id": chk.employee_id, "name": emp.name if emp else None,
                         "employee_code": emp.employee_code if emp else None,
                         "designation": emp.designation if emp else None,
                         "joined": emp.join_date.date().isoformat() if emp and emp.join_date else None},
            "company": ent.name if ent else None, "candidate_id": chk.candidate_id,
            "makers": [{"id": m, "name": names.get(m)} for m in chk.makers or []],
            "pay": {"basis": (emp.pay_basis if emp else None) or "monthly", "monthly_salary": data["monthly_salary"],
                    "pay_rate": data["pay_rate"]},
            "bank": {"mode": s.payment_mode if s else None, "name": s.bank_name if s else None,
                     "account": data["bank_account"], "ifsc": data["bank_ifsc"], "iban": data["iban"]},
            "ids": {"pan": data["pan"], "uan": data["uan"]},
            "note": chk.note, "decided_by": names.get(chk.decided_by),
            "decided_at": chk.decided_at.isoformat() + "Z" if chk.decided_at else None,
            "created_at": chk.created_at.isoformat() + "Z" if chk.created_at else None,
            "can_approve": approving and _may(viewer, chk, True), "can_return": approving and _may(viewer, chk, False),
            "can_resubmit": chk.status == "returned" and viewer.id != chk.employee_id,
            "can_reveal": sorted(f for f in REVEALABLE
                                 if raw.get(f) and field_security.may_reveal(db, viewer, f, chk.employee_id))}


def reveal(db: Session, viewer: Employee, chk: PayrollCheck, fields: list[str], request=None) -> dict:
    """A new hire's full ID and account numbers, for Payroll to check against the papers; each Show is logged."""
    from app.models.compliance import EmployeeStatutory
    from app.services import field_security
    s = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == chk.employee_id).first()
    wanted = {f: getattr(s, f) for f in dict.fromkeys(fields) if f in REVEALABLE and s is not None and getattr(s, f)}
    if not wanted:
        raise HTTPException(422, "Nothing to show")
    return field_security.reveal(db, viewer, chk.employee_id, wanted, request=request, screen="new_hires")


def _may(viewer: Employee, chk: PayrollCheck, approving: bool) -> bool:
    return can_decide(viewer, approving) and viewer.id != chk.employee_id and viewer.id not in (chk.makers or [])


def listing(db: Session, viewer: Employee, status: str | None = "pending", employee_id: int | None = None) -> list[dict]:
    q = db.query(PayrollCheck)
    if status:
        q = q.filter(PayrollCheck.status == status)
    if employee_id:
        q = q.filter(PayrollCheck.employee_id == employee_id)
    rows = [c for c in q.order_by(PayrollCheck.created_at.desc()).limit(500)
            if db.query(Employee.id).filter(Employee.id == c.employee_id).first() is not None]   # in this HR's scope
    ids = {i for c in rows for i in [*(c.makers or []), c.decided_by] if i}
    names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or [-1]))}
    return [view(db, c, viewer, names) for c in rows]


def status_of(db: Session, employee_id: int) -> dict | None:
    """The latest check of a person, for their profile (no pay or bank details)."""
    c = (db.query(PayrollCheck).filter(PayrollCheck.employee_id == employee_id)
         .order_by(PayrollCheck.created_at.desc()).first())
    return {"id": c.id, "status": c.status, "note": c.note if c.status == "returned" else None} if c else None


def inbox_items(db: Session, user: Employee) -> list[dict]:
    """Pay HR: new hires to check (not their own and not ones they made); makers: ones Payroll returned."""
    if user.role != "admin":
        return []
    out = []
    may = can_decide(user)
    for c in (db.query(PayrollCheck).filter(PayrollCheck.status.in_(OPEN))
              .order_by(PayrollCheck.created_at).limit(200)):
        emp = db.query(Employee).filter(Employee.id == c.employee_id).first()
        if emp is None:
            continue
        joined = f"joined {emp.join_date:%d %b %Y}" if emp.join_date else "no joining day"
        who = {"id": emp.id, "name": emp.name, "employee_code": emp.employee_code}
        if c.status == "pending" and may and _may(user, c, True):
            out.append({"kind": "payroll_check", "id": c.id, "title": f"New hire to check: {emp.name}",
                        "subtitle": f"{SOURCE_LABELS.get(c.source, c.source)} · {joined} · pay, bank and IDs",
                        "employee": who, "created_at": c.created_at.isoformat() if c.created_at else None,
                        "overdue": bool(c.created_at and (datetime.utcnow() - c.created_at).days >= 2),
                        "link": "/payroll?tab=new-hires", "actions": []})
        elif c.status == "returned" and user.id in (c.makers or []):
            out.append({"kind": "payroll_check_returned", "id": c.id, "title": f"Payroll returned: {emp.name}",
                        "subtitle": (c.note or "")[:140], "employee": who,
                        "created_at": c.decided_at.isoformat() if c.decided_at else None, "overdue": False,
                        "link": f"/employees/{emp.id}", "actions": []})
    return out
