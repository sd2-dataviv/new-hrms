"""
Phase 7 (§66): a company's payroll controls (legal_entities.rules).

  finalise_checker   Send for Finalising, then another pay HR person finalises (on for new companies)
  pay_day            the usual pay day: "last" (the pay month's last day) or 1-28 (that day of the next month);
                     a payment batch's pay date starts from it
  send(db, ids, user)            drafts marked sent (only by who computed them; anyone for the automatic run's)
  check_finalise(db, rows, user) refuses what the rule refuses; returns the companies where a sole pay HR person
                                 finalised their own (audited by the caller)
"""
from __future__ import annotations

import calendar
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.payroll import PayrollRecord


RULE_KEYS = ("finalise_checker", "pay_day")


def check_rule(k: str, v):
    """A payroll control sent with a company's rules (a new company, or its fixtures)."""
    if k == "finalise_checker":
        if not isinstance(v, bool):
            raise ValueError("finalise_checker must be true or false")
        return v
    if v != "last" and not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 28):
        raise ValueError("pay_day: last, or 1 to 28 (that day of the next month)")
    return v


def entity_for(db: Session, entity_id: int | None):
    from app.models.org import LegalEntity
    from app.services import org_scope
    ent = db.get(LegalEntity, entity_id) if entity_id else org_scope.default_entity(db)
    if ent is None:
        raise HTTPException(404, "Company not found")
    return ent


def checker_on(ent) -> bool:
    return bool(ent is not None and (ent.rules or {}).get("finalise_checker"))


def checker_for(db: Session, entity_id: int | None) -> bool:
    from app.models.org import LegalEntity
    from app.services import org_scope
    return checker_on(db.get(LegalEntity, entity_id) if entity_id else org_scope.default_entity(db))


def pay_day_of(ent) -> str | int:
    v = (ent.rules or {}).get("pay_day") if ent is not None else None
    return v if isinstance(v, int) and 1 <= v <= 28 else "last"


def usual_pay_date(ent, year: int, month: int) -> date:
    d = pay_day_of(ent)
    if d == "last":
        return date(year, month, calendar.monthrange(year, month)[1])
    y, m = (year + 1, 1) if month == 12 else (year, month + 1)
    return date(y, m, d)


def view(db: Session, ent) -> dict:
    from app.services import pay_approvers
    return {"entity_id": ent.id, "entity": ent.name, "finalise_checker": checker_on(ent), "pay_day": pay_day_of(ent),
            "approvers": len(pay_approvers.approvers(db, ent.id))}


def save(db: Session, hr: Employee, ent, data: dict, request=None) -> dict:
    before = view(db, ent)
    rules = dict(ent.rules or {})
    if "finalise_checker" in data and data["finalise_checker"] is not None:
        rules["finalise_checker"] = bool(data["finalise_checker"])
    if "pay_day" in data and data["pay_day"] is not None:
        v = data["pay_day"]
        if v != "last" and not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 28):
            raise HTTPException(422, [{"loc": ["body", "pay_day"], "msg": "The last day of the month, or day 1 to 28 "
                                       "of the next month", "type": "value_error"}])
        rules["pay_day"] = v
    ent.rules = rules
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payroll_controls_saved", hr.id, {"entity": ent.name, "before": before, "after": view(db, ent)},
               request=request, resource_type="company", resource_id=ent.id)
    return view(db, ent)


def _entity_of(db: Session, r: PayrollRecord):
    from app.services import org_scope
    return org_scope.entity_of(db, r.employee) if r.employee is not None else org_scope.default_entity(db)


def send(db: Session, record_ids: list[int], user: Employee, request=None) -> list[PayrollRecord]:
    rows = (db.query(PayrollRecord).filter(PayrollRecord.id.in_(record_ids or [-1]),
                                           PayrollRecord.status == "draft").all())
    if not rows:
        raise HTTPException(409, "No draft payslips to send")
    others = [r for r in rows if r.computed_by and r.computed_by != user.id]
    if others:
        who = db.get(Employee, others[0].computed_by)
        raise AppError(403, f"{who.name if who else 'Another HR person'} computed {len(others)} of these payslips: "
                            "they send them for finalising, or compute them again yourself", code="maker_sends")
    now = datetime.utcnow()
    for r in rows:
        r.sent_by, r.sent_at = user.id, now
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "payroll_sent_for_finalising", user.id, {"record_ids": [r.id for r in rows], "count": len(rows)},
               request=request, resource_type="payroll")
    return rows


def inbox_items(db: Session, user: Employee) -> list[dict]:
    """Payslips sent for finalising that this pay HR person may finalise (they neither computed nor sent them)."""
    from app.services import inbox, pay_approvers
    if not pay_approvers.can_decide(user):
        return []
    by: dict[tuple, list] = {}
    for r in (db.query(PayrollRecord).filter(PayrollRecord.status == "draft", PayrollRecord.sent_by.isnot(None),
                                             PayrollRecord.sent_by != user.id)
              .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).limit(5000)):
        if r.computed_by == user.id:
            continue
        by.setdefault((r.year, r.month), []).append(r)
    return [{"kind": "payroll_sent", "id": y * 100 + m, "title": f"Payroll {m:02d}/{y}: {len(rs)} sent for finalising",
             "subtitle": "Checked by another pay HR person: you finalise them", "employee": None,
             "created_at": inbox._iso(min(r.sent_at for r in rs if r.sent_at)),
             "overdue": inbox._overdue(min(r.sent_at for r in rs if r.sent_at)), "link": "/payroll?tab=run",
             "actions": []} for (y, m), rs in sorted(by.items(), reverse=True)[:3]]


def judge(db: Session, rows: list[PayrollRecord], user: Employee) -> dict[int, tuple[str | None, int | None]]:
    """Per draft payslip, what the rule says for this user: (None = may finalise | "send" = send it first |
    "mine" = another pay HR person finalises it | "sole" = may, as the only one who may approve; company id)."""
    from app.services import pay_approvers
    ents, others, out = {}, {}, {}
    for r in rows:
        if r.status == "final":
            continue
        key = ("site", r.employee.location_id) if r.employee is not None else ("none", None)
        if key not in ents:
            ents[key] = _entity_of(db, r)
        ent = ents[key]
        eid = ent.id if ent is not None else None
        if not checker_on(ent):
            out[r.id] = (None, eid)
        elif not r.sent_by:
            out[r.id] = ("send", eid)
        elif user.id in (r.computed_by, r.sent_by):
            if eid not in others:
                others[eid] = any(i != user.id for i in pay_approvers.approvers(db, eid))
            out[r.id] = ("mine" if others[eid] else "sole", eid)
        else:
            out[r.id] = (None, eid)
    return out


def check_finalise(db: Session, rows: list[PayrollRecord], user: Employee) -> set[int]:
    said = judge(db, rows, user)
    not_sent = [r for r in rows if said.get(r.id, (None,))[0] == "send"]
    mine = [r for r in rows if said.get(r.id, (None,))[0] == "mine"]
    sole = {eid for k, eid in said.values() if k == "sole"}

    def names(rs):
        return ", ".join(r.employee.name if r.employee else str(r.employee_id) for r in rs[:5]) + (
            f" and {len(rs) - 5} more" if len(rs) > 5 else "")
    if not_sent:
        raise AppError(409, f"Send {len(not_sent)} payslip{'s' if len(not_sent) != 1 else ''} for finalising first "
                            f"({names(not_sent)}): another pay HR person then finalises them", code="not_sent")
    if mine:
        raise AppError(403, f"You computed or sent {len(mine)} of these payslips ({names(mine)}): another pay HR "
                            "person finalises them", code="maker_cannot_approve")
    return sole
