"""
48 A5: a company's authorised signatories, and signing its letters before they go out.

  listed / add / remove      the company's list (kept when removed: who, when)
  pick                       the person HR chose, as printed on the letter (a snapshot in offer.terms)
  ask                        puts that person on a draft letter and tells them it waits
  sign / send_back           only that person; the drawn signature and the date go on the letter
  waiting_for                the drafts one person has to sign
  band_text                  §66 phase 1: an offer above the band is signed by someone other than its maker

A letter's terms keep signatory {id, person_id, name, designation, authority} and
sign {status: waiting / signed / returned, asked_by, asked_at, at, drawing, note}.
"""
from __future__ import annotations

import html as html_lib
import os
import secrets
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.candidate import Candidate, Offer
from app.models.employee import Employee
from app.models.signatory import AuthorisedSignatory as S


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "type": "value_error", "msg": msg}])


def _now() -> str:
    return datetime.utcnow().isoformat(timespec="seconds")


def person(db: Session, pid: int | None) -> Employee | None:
    return (db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == pid).first() if pid else None)


# ─────────────────────────────────────────────────────────────── the list

def view(db: Session, s: S) -> dict:
    p = person(db, s.person_id)
    return {"id": s.id, "entity_id": s.entity_id, "person_id": s.person_id, "name": p.name if p else None,
            "designation": s.designation, "authority": s.authority, "active": bool(s.is_active and p and p.is_active),
            "added_at": s.created_at.isoformat() if s.created_at else None}


def listed(db: Session, entity_id: int | None) -> list[dict]:
    """The company's active signatories who still work here."""
    rows = db.query(S).filter(S.entity_id == entity_id, S.is_active.is_(True)).order_by(S.id).all() if entity_id else []
    return [x for x in (view(db, s) for s in rows) if x["active"]]


def add(db: Session, user: Employee, entity_id: int, person_id: int, designation: str | None, authority: str) -> S:
    p = person(db, person_id)
    if p is None or not p.is_active:
        raise _err("person_id", "Choose an active person")
    if p.agency_id:
        raise _err("person_id", "Contract staff can't sign for the company")
    if any(x["person_id"] == p.id for x in listed(db, entity_id)):
        raise HTTPException(409, f"{p.name} is already an authorised signatory of this company")
    title = " ".join((designation or p.designation or "").split())[:100]
    if len(title) < 2:
        raise _err("designation", "Their designation, as printed on letters")
    why = " ".join((authority or "").split())[:200]
    if len(why) < 3:
        raise _err("authority", "Where the authority comes from, e.g. Board resolution of 1 Apr 2026")
    s = S(entity_id=entity_id, person_id=p.id, designation=title, authority=why, added_by=user.id)
    db.add(s)
    db.commit()
    return s


def remove(db: Session, user: Employee, entity_id: int, sid: int) -> S:
    s = db.get(S, sid)
    if s is None or s.entity_id != entity_id or not s.is_active:
        raise HTTPException(404, "Signatory not found")
    s.is_active, s.removed_by, s.removed_at = False, user.id, datetime.utcnow()
    db.commit()
    return s


# ─────────────────────────────────────────────────────────────── on a letter

def pick(db: Session, c: Candidate, user: Employee, signatory_id: int | None = None) -> dict:
    """The signatory of this letter: the one chosen, else the user when they are on the list."""
    from app.services import candidates
    ent = candidates.entity_of(db, c)
    people = listed(db, ent.id if ent else None)
    if not people:
        raise AppError(409, f"{ent.name if ent else 'The company'} has no authorised signatory yet. Add one on "
                            "Organisation, then send the letter.", code="no_signatory")
    s = next((x for x in people if (x["id"] == signatory_id if signatory_id else x["person_id"] == user.id)), None)
    if s is None:
        raise _err("signatory_id", "Choose who signs for the company")
    return {k: s[k] for k in ("id", "person_id", "name", "designation", "authority")}


def ask(db: Session, o: Offer, user: Employee, who: dict) -> None:
    """Put this signatory on a draft letter; nothing is signed yet. The caller commits."""
    if o.status != "draft":
        raise HTTPException(409, f"This letter is {o.status}: it can't be changed now")
    if "<!--signatory-->" not in (o.html or ""):
        raise HTTPException(409, "This draft is from before signatories were kept: make it again")
    _maker_may_not_sign(o, who["person_id"])
    from app.services import candidates
    e = html_lib.escape
    html = candidates.region(o.html, "signatory", f"<b>{e(who['name'])}</b><br>{e(who['designation'])}<br>Authorised Signatory")
    html = candidates.region(html, "sign:company", candidates.SIGN_LINE)
    o.html = candidates.region(html, "date:company", "______________")
    o.html_sha256 = candidates.sha(o.html)
    o.terms = {**(o.terms or {}), "signatory": who, "sign": {"status": "waiting", "asked_by": user.id, "asked_at": _now()}}
    if who["person_id"] != user.id:
        tell(db, o, user.id)


def what(o: Offer) -> str:
    return "Appointment letter" if o.kind == "appointment" else "Offer letter"


def override_text(db: Session, o: Offer) -> str | None:
    """The signatory is told when the background check was overridden."""
    from app.services import preboarding
    if o.kind != "appointment":
        return None
    pb = preboarding.get(db, o.candidate, create=False)
    if pb is None or pb.bgv_status == "clear" or not pb.bgv_override:
        return None
    i = pb.bgv_override_info or {}
    return (f"The background check is not clear. {i.get('by_name') or 'HR'} allowed the letter without it: "
            f"{pb.bgv_override.rstrip('.')}." + (f" Risk owner: {i['risk_owner']}." if i.get("risk_owner") else ""))


def band_text(o: Offer) -> str | None:
    """§66 phase 1: the offer's pay above its vacancy's band, kept on the offer when it was made."""
    return (o.terms or {}).get("above_band") if (o.kind or "offer") == "offer" else None


def _maker_may_not_sign(o: Offer, person_id: int | None) -> None:
    """Above the band, another authorised signatory approves the offer by signing it."""
    if band_text(o) and person_id is not None and person_id == o.created_by:
        raise AppError(409, "The pay is above this job's band: choose an authorised signatory other than the "
                            "person who made the offer.", code="band_needs_other_signatory")


def tell(db: Session, o: Offer, by: int | None) -> None:
    from app.services.notification_service import notify
    warn = " ".join(x for x in (override_text(db, o), band_text(o)) if x)
    notify(db, o.terms["signatory"]["person_id"], title=f"{what(o)} to sign",
           message=f"{o.candidate.name}, {o.candidate.designation}." + (f" {warn}" if warn else ""),
           category="approval", link=f"/letters/{o.id}", created_by=by, commit=False)


def for_person(db: Session, user: Employee, oid: int) -> Offer:
    """A letter this person has to sign (404 for anyone else)."""
    o = db.query(Offer).execution_options(skip_scope=True).filter(Offer.id == oid).first()
    if o is None or ((o.terms or {}).get("signatory") or {}).get("person_id") != user.id:
        raise HTTPException(404, "Letter not found")
    return o


def _open(o: Offer) -> None:
    if o.status != "draft" or (o.terms.get("sign") or {}).get("status") != "waiting":
        raise HTTPException(409, "This letter is not waiting for your signature")


def sign(db: Session, o: Offer, user: Employee, drawing: bytes | None) -> Offer:
    """The company's signature, before the candidate sees the letter. It is kept with the letter."""
    from app.services import candidates, filestore
    _open(o)
    who = o.terms["signatory"]
    if who["person_id"] != user.id:
        raise AppError(403, f"Only {who['name']} can sign this letter", code="not_the_signatory")
    _maker_may_not_sign(o, user.id)
    row = db.get(S, who["id"])
    if row is None or not row.is_active:
        raise HTTPException(409, f"{who['name']} is no longer an authorised signatory: HR has to choose another")
    if not drawing:
        raise _err("drawing", "Sign in the box")
    now = datetime.utcnow()
    name = f"sign-{o.id}-{secrets.token_hex(6)}.png"
    os.makedirs(candidates.OFFERS_DIR, exist_ok=True)
    filestore.write(os.path.join(candidates.OFFERS_DIR, name), drawing)
    o.html = candidates.fill_signature(o.html, "company", who["name"], candidates.site_day(db, o.candidate, now), drawing)
    o.html_sha256 = candidates.sha(o.html)
    o.terms = {**o.terms, "sign": {**o.terms["sign"], "status": "signed", "at": now.isoformat(timespec="seconds"),
                                   "drawing": name, "override_seen": override_text(db, o),
                                   "above_band_seen": band_text(o)}}
    _tell_asker(db, o, user, "signed", f"{user.name} signed it for {o.candidate.name}: send it now.")
    db.commit()
    return o


def send_back(db: Session, o: Offer, user: Employee, note: str) -> Offer:
    _open(o)
    note = " ".join((note or "").split())[:300]
    if len(note) < 3:
        raise _err("note", "Say what is wrong")
    o.terms = {**o.terms, "sign": {**o.terms["sign"], "status": "returned", "at": _now(), "note": note}}
    _tell_asker(db, o, user, "not signed", f"{user.name} sent back {o.candidate.name}'s letter: {note}")
    db.commit()
    return o


def _tell_asker(db: Session, o: Offer, user: Employee, did: str, message: str) -> None:
    asked = o.terms["sign"].get("asked_by")
    if asked and asked != user.id:
        from app.services.notification_service import notify
        notify(db, asked, title=f"{what(o)} {did}", message=message, category="approval",
               link=f"/joiners/{o.candidate_id}", created_by=user.id, commit=False)


def ensure_signed(o: Offer) -> None:
    """Before a draft goes out."""
    t = o.terms or {}
    st = (t.get("sign") or {}).get("status")
    if st == "signed":
        _maker_may_not_sign(o, (t.get("signatory") or {}).get("person_id"))
        return
    if st == "waiting":
        raise AppError(409, f"{t['signatory']['name']} has not signed this letter yet", code="not_signed")
    raise AppError(409, "Choose who signs for the company first", code="not_signed")


def waiting_for(db: Session, user: Employee) -> list[Offer]:
    rows = (db.query(Offer).execution_options(skip_scope=True).filter(Offer.status == "draft")
            .order_by(Offer.id.desc()).limit(1000))
    return [o for o in rows if ((o.terms or {}).get("signatory") or {}).get("person_id") == user.id
            and (o.terms.get("sign") or {}).get("status") == "waiting"]


def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _iso, _overdue
    out = []
    for o in waiting_for(db, user):
        warn = override_text(db, o)
        out.append({"kind": "letter_sign", "id": o.id, "title": f"{what(o)} to sign: {o.candidate.name}",
                    "subtitle": o.candidate.designation + (" · background check overridden" if warn else "")
                    + (" · pay above band" if band_text(o) else ""),
                    "employee": None, "created_at": _iso(o.created_at), "overdue": _overdue(o.created_at),
                    "link": f"/letters/{o.id}", "actions": []})
    return out
