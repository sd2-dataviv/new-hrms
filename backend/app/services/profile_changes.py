"""
Phase 14 F: profile change requests, the directory and the org chart.

  request(...)       the person asks to change their name, phone, address, emergency contact or bank
                     (one pending per group; proof needed for name and bank); HR is told
  approve / reject   HR; approving applies it (audited before / after, a bank account masked)
  bank change        the person is told at once (and the old phone, if it changed in the last 30 days);
                     employee_statutory.bank_changed_at lets payroll flag it that month
  directory(...)     active people; a phone only if they allow it (HR sees all)
  org_chart(...)     the reporting lines, flat (the screen builds the tree)
"""
from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.profile_change import GROUPS, ProfileChangeRequest
from app.services import field_security, profile_photo

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "profile")
MAX_FILE = 8 * 1024 * 1024
TYPES = {"application/pdf": (b"%PDF",), "image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",), "image/webp": (b"RIFF",)}
PROOF_NEEDED = ("name", "bank")
LABELS = {"name": "Name", "phone": "Phone", "address": "Address", "emergency": "Emergency contact", "bank": "Bank account"}
IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
IBAN = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$")


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _country(db: Session, emp: Employee) -> str | None:
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    return ent.country if ent else None


def mask(account: str | None) -> str | None:
    if not account:
        return None
    a = str(account)
    return "•" * max(0, len(a) - 4) + a[-4:]


def _statutory(db: Session, emp: Employee, create: bool = False):
    from app.models.compliance import EmployeeStatutory
    st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
    if st is None and create:
        st = EmployeeStatutory(employee_id=emp.id)
        db.add(st)
        db.flush()
    return st


def current(db: Session, emp: Employee, group: str, full: bool = False) -> dict:
    """The value now (bank masked unless `full`)."""
    if group == "name":
        return {"name": emp.name}
    if group == "phone":
        return {"phone": emp.phone}
    if group == "address":
        return dict(emp.address or {})
    if group == "emergency":
        return dict(emp.emergency_contact or {})
    st = _statutory(db, emp)
    if st is None:
        return {}
    acc = st.bank_account if full else mask(st.bank_account)
    iban = st.iban if full else mask(st.iban)
    return {k: v for k, v in {"bank_name": st.bank_name, "account": acc, "ifsc": st.bank_ifsc, "iban": iban}.items() if v}


def _clean(db: Session, emp: Employee, group: str, v: dict) -> dict:
    from app.services import messaging
    v = v or {}

    def s(k, n=120):
        return str(v.get(k) or "").strip()[:n]
    if group == "name":
        name = re.sub(r"\s+", " ", s("name", 100))
        if len(name) < 2:
            raise _err("name", "The full name, as on your ID")
        if name == (emp.name or ""):
            raise _err("name", "That is your name now")
        return {"name": name}
    if group == "phone":
        ph = messaging.e164(s("phone", 20), _country(db, emp))
        if not ph:
            raise _err("phone", "A mobile number, e.g. +919812345678")
        if ph == emp.phone:
            raise _err("phone", "That is your number now")
        return {"phone": ph}
    if group == "address":
        out = {"line": s("line", 300), "city": s("city", 60), "state": s("state", 60), "pin": s("pin", 12),
               "country": s("country", 2).upper() or None}
        if len(out["line"]) < 5:
            raise _err("line", "House, street and area")
        if len(out["city"]) < 2:
            raise _err("city", "The city or town")
        if _country(db, emp) == "IN":
            out["pin"] = re.sub(r"\s", "", out["pin"])           # "411 001" is the same PIN
        if _country(db, emp) == "IN" and not re.fullmatch(r"\d{6}", out["pin"]):
            raise _err("pin", "PIN code: 6 digits")
        return {k: x for k, x in out.items() if x}
    if group == "emergency":
        name, rel = s("name", 100), s("relation", 40)
        if len(name) < 2:
            raise _err("name", "Who should we call?")
        if len(rel) < 2:
            raise _err("relation", "How they are related to you, e.g. Wife, Father")
        ph = messaging.e164(s("phone", 20), _country(db, emp))
        if not ph:
            raise _err("phone", "Their mobile number")
        if ph == emp.phone:
            raise _err("phone", "Give someone else's number, not your own")
        return {"name": name, "relation": rel, "phone": ph}
    if group == "bank":
        bank = s("bank_name", 100)
        if len(bank) < 2:
            raise _err("bank_name", "The bank's name")
        if _country(db, emp) in (None, "IN"):
            acc = re.sub(r"\s", "", s("account", 30))
            if not re.fullmatch(r"\d{6,18}", acc):
                raise _err("account", "The account number: 6 to 18 digits")
            if re.sub(r"\s", "", s("account_again", 30)) != acc:
                raise _err("account_again", "The two account numbers are not the same")
            ifsc = s("ifsc", 11).upper()
            if not IFSC.match(ifsc):
                raise _err("ifsc", "IFSC: 11 characters, like SBIN0001234")
            return {"bank_name": bank, "account": acc, "ifsc": ifsc}
        iban = re.sub(r"\s", "", s("iban", 40)).upper()
        if not IBAN.match(iban):
            raise _err("iban", "The IBAN, like AE070331234567890123456")
        if re.sub(r"\s", "", s("iban_again", 40)).upper() != iban:
            raise _err("iban_again", "The two IBANs are not the same")
        return {"bank_name": bank, "iban": iban}
    raise _err("group", "Choose what to change")


def _plain(new: dict, note: str | None) -> None:
    """Names as on an ID (no < >), and no text a spreadsheet would run as a formula (phones start with +)."""
    from app.schemas.employee import check_person_name, check_plain
    for k, v in {**new, "note": note}.items():
        if not isinstance(v, str) or k == "phone":
            continue
        try:
            (check_person_name if k == "name" else check_plain)(v)
        except ValueError as e:
            raise _err(k, str(e)) from None


def _store(prefix: str, filename: str, data: bytes) -> dict:
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 8 MB. Take the photo again, or send a smaller PDF.")
    ctype = next((t for t, m in TYPES.items() if any(data.startswith(x) for x in m)), None)
    if ctype is None:
        raise HTTPException(415, "A photo (JPG, PNG, WebP) or a PDF, please")
    os.makedirs(FILES_DIR, exist_ok=True)
    ext = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[ctype]
    stored = f"{prefix}-{secrets.token_hex(8)}{ext}"
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(os.path.join(FILES_DIR, stored), data)
    return {"stored": stored, "name": (filename or stored)[:120], "type": ctype}


def proof_path(r: ProfileChangeRequest) -> str:
    return os.path.join(FILES_DIR, os.path.basename(r.proof_stored))


def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None) -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category="approval", link=link, created_by=by, commit=False)
    db.commit()


def _hr_ids(db: Session, not_id: int | None = None) -> list[int]:
    return [h.id for h in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            if h.id != not_id]


def request(db: Session, emp: Employee, group: str, values: dict, note: str | None,
            proof: tuple[str, bytes] | None) -> ProfileChangeRequest:
    if group not in GROUPS:
        raise _err("group", "Choose what to change")
    if db.query(ProfileChangeRequest.id).filter(ProfileChangeRequest.employee_id == emp.id, ProfileChangeRequest.group == group,
                                                ProfileChangeRequest.status == "pending").first():
        raise HTTPException(409, f"A change of your {LABELS[group].lower()} is already waiting for HR: cancel it first")
    new = _clean(db, emp, group, values)
    _plain(new, note)
    if group in PROOF_NEEDED and not (proof and proof[1]):
        raise _err("proof", "A cancelled cheque or passbook photo" if group == "bank" else "A photo of your ID or the gazette")
    f = _store(f"e{emp.id}-{group}", proof[0], proof[1]) if proof and proof[1] else None
    r = ProfileChangeRequest(employee_id=emp.id, group=group, new_values=new, old_values=current(db, emp, group),
                             note=(note or "").strip()[:300] or None, status="pending",
                             proof_stored=f["stored"] if f else None, proof_name=f["name"] if f else None,
                             proof_type=f["type"] if f else None)
    db.add(r)
    try:
        db.commit()
    except IntegrityError:                                # another tab asked at the same moment
        db.rollback()
        raise HTTPException(409, f"A change of your {LABELS[group].lower()} is already waiting for HR: cancel it first")
    from app.services import org_scope            # only HR covering them; bank details: HR with pay access
    _tell(db, org_scope.hr_covering(db, emp, area="pay" if group == "bank" else None), "Profile change to approve", f"{emp.name}: {LABELS[group]}", "/profile-changes", emp.id)
    return r


def cancel(db: Session, user: Employee, r: ProfileChangeRequest) -> ProfileChangeRequest:
    if r.employee_id != user.id:
        raise HTTPException(403, "Only the person who asked")
    if r.status != "pending":
        raise HTTPException(409, f"This request is {r.status}")
    r.status = "cancelled"
    db.commit()
    return r


def _apply(db: Session, emp: Employee, r: ProfileChangeRequest) -> None:
    v = r.new_values or {}
    if r.group == "name":
        emp.name = v["name"]
    elif r.group == "phone":
        emp.phone = v["phone"]
    elif r.group == "address":
        emp.address = v
    elif r.group == "emergency":
        emp.emergency_contact = v
    elif r.group == "bank":
        st = _statutory(db, emp, create=True)
        had = bool(st.bank_account or st.iban)
        st.bank_name = v.get("bank_name")
        if v.get("account"):
            st.bank_account, st.bank_ifsc = v["account"], v.get("ifsc")
        if v.get("iban"):
            st.iban = v["iban"]
        st.payment_mode = "bank"
        if had:                                                  # a first account is not a change
            st.bank_changed_at = datetime.utcnow()


def approve(db: Session, hr: Employee, r: ProfileChangeRequest) -> ProfileChangeRequest:
    if hr.role != "admin":
        raise HTTPException(403, "HR approves profile changes")
    if hr.id == r.employee_id:
        raise HTTPException(403, "Another HR person approves your own change")
    if r.status != "pending":
        raise HTTPException(409, f"This request is {r.status}")
    emp = r.employee
    old_phone = emp.phone
    before = current(db, emp, r.group)
    _apply(db, emp, r)
    r.status, r.decided_by, r.decided_at = "approved", hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    after = current(db, emp, r.group)
    log_action(db, "profile_change_approved", hr.id, {"employee_id": emp.id, "group": r.group, "before": before, "after": after},
               resource_type="employee", resource_id=emp.id)
    label = LABELS[r.group]
    _tell(db, [emp.id], f"{label} changed", f"HR approved the change of your {label.lower()}.", "/my-profile", hr.id)
    if r.group == "bank":
        bank_alert(db, emp, after)
    elif r.group == "phone":
        _send(db, emp, old_phone, "your phone number in the HR app was changed. If this wasn't you, tell HR now.")
    return r


def _send(db: Session, emp: Employee, phone: str | None, text: str) -> None:
    try:
        from app.services import messaging
        if phone and emp.whatsapp_opt_in:
            messaging.notify_phone(db, phone, _country(db, emp), "hr_message", lang=emp.language or "en",
                                   name=(emp.name or "").split(" ")[0], message=text)
    except Exception:  # noqa: BLE001  (a message that can't go out never undoes the change)
        pass


def bank_alert(db: Session, emp: Employee, after: dict) -> None:
    """The person hears of a salary-account change at once, also on an old phone changed in the last 30 days."""
    last4 = (after.get("account") or after.get("iban") or "")[-4:]
    text = (f"your salary account was changed to ••••{last4} on {datetime.utcnow():%d %b %Y}. "
            "If this wasn't you, tell HR now.")
    _tell(db, [emp.id], "Salary account changed", f"Changed to ••••{last4}. If this wasn't you, tell HR now.", "/my-profile")
    phones = {emp.phone}
    recent = (db.query(ProfileChangeRequest).filter(ProfileChangeRequest.employee_id == emp.id,
                                                    ProfileChangeRequest.group == "phone",
                                                    ProfileChangeRequest.status == "approved",
                                                    ProfileChangeRequest.decided_at >= datetime.utcnow() - timedelta(days=30))
              .all())
    for x in recent:
        phones.add((x.old_values or {}).get("phone"))
    for ph in phones:
        _send(db, emp, ph, text)


def reject(db: Session, hr: Employee, r: ProfileChangeRequest, reason: str | None) -> ProfileChangeRequest:
    if hr.role != "admin":
        raise HTTPException(403, "HR decides profile changes")
    if hr.id == r.employee_id:
        raise HTTPException(403, "Another HR person decides your own change")
    if r.status != "pending":
        raise HTTPException(409, f"This request is {r.status}")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err("reason", "Say why, so they can ask again correctly")
    r.status, r.reject_reason, r.decided_by, r.decided_at = "rejected", reason[:300], hr.id, datetime.utcnow()
    db.commit()
    _tell(db, [r.employee_id], f"{LABELS[r.group]} not changed", reason, "/my-profile", hr.id)
    return r


def request_view(r: ProfileChangeRequest, viewer: Employee) -> dict:
    from app.core.dependencies import hr_may
    hr = viewer.role == "admin"
    new = dict(r.new_values or {})
    # the person sees their own new account masked too; so does HR without pay access (Stage 3: an HR assistant)
    if r.group == "bank" and not (hr and hr_may(viewer, "pay")):
        for k in ("account", "iban"):
            if new.get(k):
                new[k] = mask(new[k])
    e = r.employee
    return {"id": r.id, "group": r.group, "label": LABELS[r.group], "status": r.status, "new_values": new,
            "old_values": r.old_values or {}, "note": r.note, "reject_reason": r.reject_reason,
            "proof": ({"name": r.proof_name, "type": r.proof_type, "url": f"/api/profile/requests/{r.id}/proof"}
                      if r.proof_stored else None),
            "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department} if e else None,
            "created_at": r.created_at.isoformat() + "Z" if r.created_at else None,
            "decided_at": r.decided_at.isoformat() + "Z" if r.decided_at else None}


def my_profile(db: Session, emp: Employee) -> dict:
    pending = (db.query(ProfileChangeRequest).filter(ProfileChangeRequest.employee_id == emp.id)
               .order_by(ProfileChangeRequest.created_at.desc()).limit(50).all())
    return {"employee": {"id": emp.id, "name": emp.name, "email": emp.email if emp.has_email else None,
                         "employee_code": emp.employee_code, "designation": emp.designation, "department": emp.department,
                         "language": emp.language, "whatsapp_opt_in": emp.whatsapp_opt_in,
                         "directory_show_phone": bool(emp.directory_show_phone),
                         "board_hidden": bool(emp.board_hidden),
                         # roadmap 18 D: "Verify my email / phone" on My profile
                         "email_verified": bool(emp.has_email and emp.email_verified_at),
                         "phone_verified": bool(emp.phone and emp.phone_verified_at),
                         "photo": profile_photo.version(emp)},
            "country": _country(db, emp),
            "current": {g: current(db, emp, g) for g in GROUPS},
            "requests": [request_view(r, emp) for r in pending],
            "proof_needed": list(PROOF_NEEDED), "labels": LABELS}


# ─────────────────────────────────────────────────────────────── directory and org chart

def _sites(db: Session) -> dict:
    from app.models.location import Location
    return {loc.id: loc.name for loc in db.query(Location)}


def _card(e: Employee, viewer: Employee, managers: dict, sites: dict | None = None) -> dict:
    hr = viewer.role == "admin"
    m = managers.get(e.reporting_manager_id)
    return {"id": e.id, "name": e.name, "designation": e.designation, "department": e.department,
            "location_id": e.location_id, "site": (sites or {}).get(e.location_id), "manager": {"id": m.id, "name": m.name} if m else None,
            "manager_id": e.reporting_manager_id, "employee_code": e.employee_code,
            "email": e.email if e.has_email else None,
            "phone": e.phone if (hr or e.directory_show_phone or e.id == viewer.id
                                 or field_security.manager_sees_phone(viewer, e)) else None,
            "initials": "".join(p[0] for p in (e.name or "?").split()[:2]).upper(), "photo": profile_photo.version(e)}


def directory(db: Session, viewer: Employee, q: str | None = None, department: str | None = None,
              location_id: int | None = None) -> list[dict]:
    rows = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if department:
        rows = rows.filter(Employee.department == department)
    if location_id:
        rows = rows.filter(Employee.location_id == location_id)
    people = rows.order_by(Employee.name).limit(5000).all()
    sites = _sites(db)
    if q and q.strip():
        needle = q.strip().lower()
        people = [e for e in people if needle in " ".join(str(x or "") for x in (e.name, e.designation, e.department,
                                                                                e.employee_code, sites.get(e.location_id))).lower()]
    managers = {e.id: e for e in db.query(Employee).filter(Employee.id.in_({p.reporting_manager_id for p in people} - {None}))}
    return [_card(e, viewer, managers, sites) for e in people[:1000]]


DIRECTORY_PAGE_MAX = 200
DIRECTORY_PAGE_LAST = 100_000      # the highest page asked for (offset stays in range)


def directory_page(db: Session, viewer: Employee, q: str | None = None, department: str | None = None,
                   location_id: int | None = None, page: int = 1, page_size: int = 60) -> dict:
    """Stage 4: the directory a page at a time (the list stopped at 1,000 people). The search runs in the
    database, on the same fields as before: name, job, department, employee code and site name."""
    from sqlalchemy import or_

    from app.models.location import Location
    page = max(1, min(DIRECTORY_PAGE_LAST, int(page or 1)))
    page_size = max(1, min(DIRECTORY_PAGE_MAX, int(page_size or 60)))
    rows = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if department:
        rows = rows.filter(Employee.department == department)
    if location_id:
        rows = rows.filter(Employee.location_id == location_id)
    needle = (q or "").strip()
    if needle:
        like = "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        site_ids = [i for (i,) in db.query(Location.id).filter(Location.name.ilike(like, escape="\\"))]
        conds = [Employee.name.ilike(like, escape="\\"), Employee.designation.ilike(like, escape="\\"),
                 Employee.department.ilike(like, escape="\\"), Employee.employee_code.ilike(like, escape="\\")]
        if site_ids:
            conds.append(Employee.location_id.in_(site_ids))
        rows = rows.filter(or_(*conds))
    total = rows.count()
    people = rows.order_by(Employee.name, Employee.id).offset((page - 1) * page_size).limit(page_size).all()
    sites = _sites(db)
    managers = {e.id: e for e in db.query(Employee).filter(Employee.id.in_({p.reporting_manager_id for p in people} - {None}))}
    out = {"items": [_card(e, viewer, managers, sites) for e in people], "total": total, "page": page,
           "page_size": page_size, "has_more": page * page_size < total}
    if page == 1:            # for the department filter (active people's departments)
        out["departments"] = sorted(d for (d,) in db.query(Employee.department).filter(
            Employee.is_active == True, Employee.department.isnot(None), Employee.department != "").distinct())  # noqa: E712
    return out


def org_chart(db: Session, viewer: Employee) -> dict:
    people = db.query(Employee).filter(Employee.is_active == True).all()  # noqa: E712
    managers = {e.id: e for e in people}
    sites = _sites(db)
    return {"me": viewer.id, "people": [_card(e, viewer, managers, sites) for e in people]}


# ─────────────────────────────────────────────────────────────── inbox

def inbox_items(db: Session, user: Employee) -> list[dict]:
    if user.role != "admin":
        return []
    from app.services.inbox import _iso
    out = []
    for r in (db.query(ProfileChangeRequest).filter(ProfileChangeRequest.status == "pending",
                                                    ProfileChangeRequest.employee_id != user.id)
              .order_by(ProfileChangeRequest.created_at).limit(200)):
        if r.employee_id == user.id:
            continue
        e = r.employee
        out.append({"kind": "profile_change", "id": r.id, "title": f"Profile change: {e.name if e else ''}",
                    "subtitle": LABELS[r.group] + (" · proof attached" if r.proof_stored else ""),
                    "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code} if e else None,
                    "created_at": _iso(r.created_at), "overdue": False, "link": "/profile-changes",
                    "actions": [{"action": "approve", "method": "POST", "path": f"/api/profile/requests/{r.id}/approve",
                                 "needs_note": False, "label": "Approve"},
                                {"action": "reject", "method": "POST", "path": f"/api/profile/requests/{r.id}/reject",
                                 "needs_note": True, "note_required": True, "label": "Reject"}]})
    return out
