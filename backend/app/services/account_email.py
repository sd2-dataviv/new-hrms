"""Roadmap 22: change a person's sign-in email (HR for employees, the system root for Admins).

  change(db, emp, new_email, request, by_employee=, by_system=)  -> {email, warnings, invite}

- the new email must be unused (anyone, any company); outside the company domains: saved, with a warning
- the verified mark is cleared (employees.email listener) and every session ends
- the old address is told (when it is a real address and email is set up)
- a waiting invitation goes again to the new address (the old link ends)
- the face model knows people by their email: the old one stays as a face alias, so camera
  sightings still reach this person; HR is reminded to enrol the face again under the new email
- audited by the caller
"""
from __future__ import annotations

from html import escape

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.models.employee import NO_EMAIL_DOMAIN, Employee


def _err(msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", "email"], "msg": msg, "type": "value_error"}])


def change(db: Session, emp: Employee, new_email: str, request: Request | None = None, *,
           by_employee: int | None = None, by_system: int | None = None) -> dict:
    from app.models.device import FaceAlias
    from app.routers.auth import revoke_all_sessions
    from app.routers.employees import _email_warnings
    from app.services import login_security, notification_service, password_links
    new = (new_email or "").strip().lower()
    old = (emp.email or "").strip().lower()
    if not new or "@" not in new:
        raise _err("Write the new email")
    if login_security.domain_of(new) == NO_EMAIL_DOMAIN:
        raise _err("That is the address used for people without an email: write a real one")
    if new == old:
        raise _err("That is already their email")
    if db.query(Employee.id).execution_options(skip_scope=True).filter(Employee.email == new).first():
        raise HTTPException(400, "Someone already has this email")
    if db.query(FaceAlias.id).execution_options(skip_scope=True).filter(FaceAlias.email == new).first():
        raise HTTPException(400, "This email is linked to someone's face on the cameras (Devices → aliases)")
    had_real = bool(old) and login_security.domain_of(old) != NO_EMAIL_DOMAIN
    emp.email = new                                             # clears email_verified_at (listener)
    if had_real and not db.query(FaceAlias.id).execution_options(skip_scope=True).filter(FaceAlias.email == old).first():
        db.add(FaceAlias(email=old, employee_id=emp.id, created_by=by_employee))
    ended = revoke_all_sessions(db, emp.id)
    db.commit()
    db.refresh(emp)
    if had_real and password_links.email_ready():
        masked = f"{new[:2]}•••@{new.split('@', 1)[1]}"
        password_links._send(old, "Your sign-in email was changed",
                             f"<p>Hi {escape(emp.name)},</p><p>Your sign-in email was changed to "
                             f"<b>{escape(masked)}</b>. If you didn't expect this, tell HR now.</p>")
    invite = None
    if emp.password_pending_at is not None:
        out = password_links.issue(db, emp, "invite", request=request, by_system=by_system, by_employee=by_employee)
        invite = {"emailed": out["emailed"], "url": None if out["emailed"] else out["url"],
                  "expires_at": out["expires_at"]}
    if had_real:
        for h in db.query(Employee).execution_options(skip_scope=True).filter(
                Employee.role == "admin", Employee.is_active == True).all():  # noqa: E712
            notification_service.notify(db, h.id, "Enrol a face again",
                                        f"{emp.name}'s email changed to {new}. The cameras still know them by the "
                                        "old one (kept as an alias); enrol the face again under the new email.",
                                        category="attendance", link="/face-attendance", created_by=by_employee,
                                        commit=False)
        db.commit()
    return {"email": new, "previous": old, "sessions_ended": ended, "invite": invite,
            "warnings": _email_warnings(db, new)}
