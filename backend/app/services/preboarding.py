"""
Phase 11 C: pre-boarding.

  start(db, candidate, base)          on an accepted offer: the pre-boarding record, the
                                      link (valid until 30 days after joining) by WhatsApp,
                                      and the onboarding journey (its D-7 tasks)
  save_section(db, pb, key, data)     checked per section and per country; a verified
                                      section is locked
  add_file / face_check               documents (type + size) and face photos (one face,
                                      big and bright enough, alive, not someone else here)
  submit(db, pb)                      everything needed is there -> HR is told
  verify / send_back                  per section; sending back tells the candidate what to fix
  set_bgv, appointment letter         -> ready when all is verified, BGV clear (or HR's
                                      reason) and the appointment letter signed both ways
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import secrets
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError

from app.models.app_setting import AppSetting
from app.models.candidate import Candidate, Offer
from app.models.employee import Employee
from app.models.preboarding import DOC_KINDS, FACE_SLOTS, SECTIONS, CandidateFile, Preboarding
from app.services import org_scope

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "preboarding")
MAX_FILE = 8 * 1024 * 1024
MAX_FACE_PIXELS = 50_000_000         # a 50 MP phone photo; more is refused before it is decoded
TYPES = {"application/pdf": (b"%PDF",), "image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",), "image/webp": (b"RIFF",)}
GULF = ("AE", "SA", "QA", "KW", "OM", "BH")
IBAN_LEN = {"AE": 23, "SA": 24, "QA": 29, "KW": 30, "OM": 23, "BH": 22}
REQUIRED_DOCS = {"IN": ["photo", "pan_card", "aadhaar_masked"], "GULF": ["photo", "passport"],
                 "JM": ["photo", "national_id"]}                          # §79: a valid photo ID
SETTINGS_KEY = "preboarding"
DEFAULTS = {"sections": {s: True for s in SECTIONS}, "documents": REQUIRED_DOCS, "min_age": 18,
            "policies": True}                                # §77: policies to accept on the join link
LINK_DAYS_AFTER_JOINING = 30


def _err(field: str, msg: str):
    return {"loc": ["body", *field.split(".")], "msg": msg, "type": "value_error"}


def settings_of(db: Session) -> dict:
    import json
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    out = {**DEFAULTS, **saved}
    out["sections"] = {**DEFAULTS["sections"], **(saved.get("sections") or {})}
    out["sections"]["consent"] = True                       # always
    return out


def save_settings(db: Session, changes: dict) -> dict:
    import json
    cur = settings_of(db)
    if "sections" in changes:
        cur["sections"].update({k: bool(v) for k, v in changes["sections"].items() if k in SECTIONS})
    if "documents" in changes:
        cur["documents"] = {k: [d for d in v if d in DOC_KINDS] for k, v in changes["documents"].items() if k in ("IN", "GULF", "JM")}
    if "min_age" in changes:
        cur["min_age"] = int(changes["min_age"])
    if "policies" in changes:                               # §77: policies to accept on the join link
        cur["policies"] = bool(changes["policies"])
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return settings_of(db)


def country_of(db: Session, c: Candidate) -> str:
    from app.services import candidates
    ent = candidates.entity_of(db, c)
    return (ent.country if ent else "IN") or "IN"


def region(country: str) -> str:
    return "JM" if country == "JM" else "GULF" if country in GULF else "IN"


def enabled(db: Session, c: Candidate | None = None) -> list[str]:
    """The parts asked for. 48 B4: no face photos when the joiner's site punches by Button."""
    s = settings_of(db)["sections"]
    button = c is not None and c.location is not None and (c.location.punch_method or "face") == "button"
    return [k for k in SECTIONS if s.get(k) and not (k == "faces" and button)]


def country_list(db: Session, c: Candidate) -> list[str]:
    docs = settings_of(db)["documents"]                    # §79: a region never saved keeps its default
    r = region(country_of(db, c))
    return list(docs[r] if r in docs else REQUIRED_DOCS.get(r, []))


def required_docs(db: Session, c: Candidate) -> list[str]:
    """Phase 5: the joiner's required documents due by Day 1 (their set); before the rows exist, the country list."""
    from app.services import joiner_documents
    owed = joiner_documents.required_by_joining(db, c)
    return owed if owed is not None else country_list(db, c)


# ─────────────────────────────────────────────────────────────── checks

def iban_ok(iban: str) -> bool:
    s = re.sub(r"\s+", "", iban or "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return False
    n = "".join(str(int(ch, 36)) for ch in s[4:] + s[:4])
    return int(n) % 97 == 1


def _text(d: dict, key: str, label: str, errors: list, min_len=2, max_len=120, required=True) -> str | None:
    v = " ".join(str(d.get(key) or "").split())
    if not v:
        if required:
            errors.append(_err(key, f"{label}: required"))
        return None
    if len(v) < min_len or len(v) > max_len:
        errors.append(_err(key, f"{label}: {min_len} to {max_len} characters"))
    return v[:max_len]


def _date(d: dict, key: str, label: str, errors: list, required=True) -> date | None:
    v = d.get(key)
    if not v:
        if required:
            errors.append(_err(key, f"{label}: required"))
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        errors.append(_err(key, f"{label}: a date like 1998-04-21"))
        return None


def check_section(db: Session, c: Candidate, key: str, d: dict) -> dict:
    """The section's cleaned values, or 422 with every field problem at once."""
    from app.services import messaging
    d = d or {}
    errors: list = []
    country = country_of(db, c)
    out: dict = {}
    if key == "personal":
        out["name_as_id"] = _text(d, "name_as_id", "Name as on your ID", errors)
        dob = _date(d, "dob", "Date of birth", errors)
        if dob:
            age = (date.today() - dob).days // 365
            if age < settings_of(db)["min_age"]:
                errors.append(_err("dob", f"You must be at least {settings_of(db)['min_age']} years old"))
            elif age > 75:
                errors.append(_err("dob", "Check the year of birth"))
            out["dob"] = dob.isoformat()
        g = d.get("gender")
        if g not in ("male", "female", "other", "prefer_not"):
            errors.append(_err("gender", "Gender: choose one"))
        out["gender"] = g
        m = d.get("marital")
        out["marital"] = m if m in ("single", "married", "other") else None
        out["father_or_spouse"] = _text(d, "father_or_spouse", "Father's or spouse's name", errors, required=country == "IN")
        out["address"] = _text(d, "address", "Address", errors, min_len=5, max_len=300)
        out["city"] = _text(d, "city", "City", errors, max_len=60)
        out["state"] = _text(d, "state", "State / emirate / region", errors, max_len=60, required=country == "IN")
        pc = re.sub(r"\s", "", str(d.get("postal_code") or ""))
        if country == "IN" and not re.fullmatch(r"\d{6}", pc):
            errors.append(_err("postal_code", "PIN code: 6 digits"))
        out["postal_code"] = pc or None
        out["emergency_name"] = _text(d, "emergency_name", "Emergency contact's name", errors)
        out["emergency_relation"] = _text(d, "emergency_relation", "Relation", errors, max_len=40)
        ep = messaging.e164(str(d.get("emergency_phone") or ""), country)
        if not ep:
            errors.append(_err("emergency_phone", "Emergency contact's mobile number"))
        elif ep == c.phone:
            errors.append(_err("emergency_phone", "Give someone else's number, not your own"))
        out["emergency_phone"] = ep
    elif key == "bank":
        out["holder"] = _text(d, "holder", "Account holder's name", errors)
        if region(country) == "IN":
            acc = re.sub(r"\s", "", str(d.get("account_number") or ""))
            if not re.fullmatch(r"\d{9,18}", acc):
                errors.append(_err("account_number", "Account number: 9 to 18 digits"))
            elif re.sub(r"\s", "", str(d.get("account_number_again") or "")) != acc:
                errors.append(_err("account_number_again", "The two account numbers are not the same"))
            ifsc = str(d.get("ifsc") or "").strip().upper()
            if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
                errors.append(_err("ifsc", "IFSC: 11 characters, like SBIN0001234 (the 5th is a zero)"))
            out.update(account_number=acc, ifsc=ifsc, bank_name=_text(d, "bank_name", "Bank", errors, required=False))
        elif region(country) == "JM":                                   # §79: account and bank / branch code
            acc = re.sub(r"[\s-]", "", str(d.get("account_number") or ""))
            if not re.fullmatch(r"\d{6,18}", acc):
                errors.append(_err("account_number", "Account number: 6 to 18 digits"))
            elif re.sub(r"[\s-]", "", str(d.get("account_number_again") or "")) != acc:
                errors.append(_err("account_number_again", "The two account numbers are not the same"))
            branch = re.sub(r"[\s|/-]", "", str(d.get("branch_code") or "")).upper()
            if branch and not re.fullmatch(r"[A-Z0-9]{3,11}", branch):
                errors.append(_err("branch_code", "Bank and branch code: 3 to 11 letters or digits, like 077035"))
            out.update(account_number=acc, branch_code=branch or None, bank_name=_text(d, "bank_name", "Bank", errors))
        else:
            iban = re.sub(r"\s", "", str(d.get("iban") or "")).upper()
            if not iban_ok(iban):
                errors.append(_err("iban", "This IBAN is not valid; check the digits"))
            elif iban[:2] != country or len(iban) != IBAN_LEN.get(country, len(iban)):
                errors.append(_err("iban", f"An IBAN from this country starts with {country} and has "
                                           f"{IBAN_LEN.get(country)} characters"))
            out.update(iban=iban, bank_name=_text(d, "bank_name", "Bank", errors))
    elif key == "ids":
        if region(country) == "IN":
            pan = str(d.get("pan") or "").strip().upper()
            if not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan):
                errors.append(_err("pan", "PAN: 10 characters, like ABCDE1234F"))
            last4 = re.sub(r"\D", "", str(d.get("aadhaar_last4") or ""))
            if len(last4) != 4:
                errors.append(_err("aadhaar_last4", "Only the last 4 digits of your Aadhaar"))
            if len(re.sub(r"\D", "", str(d.get("aadhaar_last4") or ""))) > 4:
                errors.append(_err("aadhaar_last4", "Type only the last 4 digits; we never keep the full number"))
            uan = re.sub(r"\D", "", str(d.get("uan") or ""))
            if uan and len(uan) != 12:
                errors.append(_err("uan", "UAN: 12 digits (leave empty if you never had PF)"))
            out.update(pan=pan, aadhaar_last4=last4, uan=uan or None)
        elif region(country) == "JM":                                   # §79: TRN and NIS number
            trn = re.sub(r"[\s-]", "", str(d.get("trn") or ""))
            if not re.fullmatch(r"\d{9}", trn):
                errors.append(_err("trn", "TRN: 9 digits, like 123-456-789"))
            nis = re.sub(r"[\s-]", "", str(d.get("nis_number") or "")).upper()
            if nis and not re.fullmatch(r"[A-Z0-9]{6,12}", nis):
                errors.append(_err("nis_number", "NIS number: 6 to 12 letters or digits, like A123456"))
            out.update(trn=trn, nis_number=nis or None)
        else:
            pno = str(d.get("passport_no") or "").strip().upper()
            if not re.fullmatch(r"[A-Z0-9]{6,12}", pno):
                errors.append(_err("passport_no", "Passport number: 6 to 12 letters and digits"))
            exp = _date(d, "passport_expiry", "Passport expiry", errors)
            if exp and exp <= c.joining_date:
                errors.append(_err("passport_expiry", "The passport expires before you join; renew it first"))
            out.update(passport_no=pno, passport_expiry=exp.isoformat() if exp else None,
                       passport_country=str(d.get("passport_country") or "").upper()[:2] or None)
            nid = re.sub(r"[\s-]", "", str(d.get("national_id") or ""))
            if nid:
                ok = {"AE": r"784\d{12}", "SA": r"[12]\d{9}", "QA": r"\d{11}", "KW": r"\d{12}", "OM": r"\d{8,9}",
                      "BH": r"\d{9}"}.get(country, r"\d{6,15}")
                if not re.fullmatch(ok, nid):
                    errors.append(_err("national_id", "This ID number does not look right for this country"))
            out["national_id"] = nid or None
            vexp = _date(d, "visa_expiry", "Visa expiry", errors, required=False)
            if vexp and vexp < date.today():
                errors.append(_err("visa_expiry", "This visa has expired: leave it empty if a new one is being made"))
            out.update(visa_no=str(d.get("visa_no") or "").strip()[:30] or None,
                       visa_expiry=vexp.isoformat() if vexp else None)
    elif key == "nominees":
        rows = d.get("nominees") or []
        if not isinstance(rows, list) or not rows:
            errors.append(_err("nominees", "Add at least one nominee"))
            rows = []
        if len(rows) > 5:
            errors.append(_err("nominees", "At most 5 nominees"))
        clean, total = [], 0.0
        for i, r in enumerate(rows[:5]):
            r = r or {}
            name = " ".join(str(r.get("name") or "").split())
            rel = " ".join(str(r.get("relation") or "").split())
            try:
                share = float(r.get("share"))
            except (TypeError, ValueError):
                share = -1
            if len(name) < 2:
                errors.append(_err(f"nominees.{i}.name", "Nominee's name"))
            if not rel:
                errors.append(_err(f"nominees.{i}.relation", "Relation"))
            if not 0 < share <= 100:
                errors.append(_err(f"nominees.{i}.share", "Share: 1 to 100 %"))
            total += max(share, 0)
            clean.append({"name": name, "relation": rel, "share": share,
                          "dob": str(r.get("dob") or "")[:10] or None})
        if rows and abs(total - 100) > 0.01:
            errors.append(_err("nominees", f"The shares add up to {total:g} %; they must add up to 100 %"))
        out["nominees"] = clean
    elif key == "consent":
        if d.get("accepted") is not True:
            errors.append(_err("accepted", "Please read and accept to continue"))
        out = {"accepted": True, "whatsapp_opt_in": bool(d.get("whatsapp_opt_in")),
               "text_version": CONSENT_VERSION, "at": datetime.utcnow().isoformat(timespec="seconds")}
    else:
        raise HTTPException(400, f"{key} is filled with uploads, not a form")
    if errors:
        raise HTTPException(422, errors)
    return out


CONSENT_VERSION = "2026-11-28"
CONSENT_TEXT = ("I agree that the company keeps and uses the details and documents I give here for my employment: "
                "pay, statutory filings (PF, ESI, tax, WPS / social insurance), background check, attendance by "
                "face recognition at the site, and messages about my work. I can ask HR to see or correct them.")
# For HR only: the wording is to be confirmed by the company's legal advisor (India DPDP Act 2023, UAE / KSA PDPL)


# ─────────────────────────────────────────────────────────────── the record

def get(db: Session, c: Candidate, create: bool = True) -> Preboarding | None:
    pb = db.query(Preboarding).filter(Preboarding.candidate_id == c.id).first()
    if pb is None and create:
        pb = Preboarding(candidate_id=c.id, data={}, sections={})
        db.add(pb)
        db.flush()
    return pb


def _state(pb: Preboarding, key: str) -> dict:
    return dict((pb.sections or {}).get(key) or {"status": "empty"})


def _set_state(pb: Preboarding, key: str, **kw) -> None:
    s = dict(pb.sections or {})
    s[key] = {**_state(pb, key), **kw, "at": datetime.utcnow().isoformat(timespec="seconds")}
    pb.sections = s


def files(db: Session, c: Candidate) -> list[CandidateFile]:
    return db.query(CandidateFile).filter(CandidateFile.candidate_id == c.id).order_by(CandidateFile.id).all()


def upload_state(db: Session, c: Candidate, pb: Preboarding) -> None:
    """documents / faces are "filled" once everything required is there."""
    fs = files(db, c)
    have = {f.kind for f in fs if f.kind != "face"}
    # a photo the face model could not check (ok: None) counts; HR looks at it
    faces = {f.slot for f in fs if f.kind == "face" and (f.check or {}).get("ok") is not False}
    for key, done in (("documents", set(required_docs(db, c)) <= have), ("faces", set(FACE_SLOTS) <= faces)):
        st = _state(pb, key)["status"]
        if st in ("verified",):
            continue
        if done and st in ("empty", "returned", "filled"):
            _set_state(pb, key, status="filled")
        elif not done and st == "filled":
            _set_state(pb, key, status="empty")


def _lock(pb: Preboarding, key: str) -> None:
    if _state(pb, key)["status"] == "verified":
        raise HTTPException(409, "HR has already checked this part; ask HR if something must change")
    if _state(pb, key)["status"] == "submitted":
        raise HTTPException(409, "You have sent this part to HR; it is being checked")


def save_section(db: Session, c: Candidate, key: str, data: dict) -> Preboarding:
    if key not in enabled(db, c):
        raise HTTPException(409, "This part is not needed")
    pb = get(db, c)
    _lock(pb, key)
    clean = check_section(db, c, key, data)
    d = dict(pb.data or {})
    d[key] = clean
    pb.data = d
    _set_state(pb, key, status="filled", note=_state(pb, key).get("note"))
    if key == "consent":
        pb.consent_at = datetime.utcnow()
    db.commit()
    return pb


# ─────────────────────────────────────────────────────────────── files and faces

def _sniff(data: bytes) -> str | None:
    for ctype, magics in TYPES.items():
        if any(data.startswith(m) for m in magics):
            return ctype
    return None


def face_check(db: Session, data: bytes, ctype: str) -> dict:
    """One face, large and bright enough, alive (if the model checks), and not a face
    already enrolled for someone else."""
    from app.services import face_model
    try:
        from PIL import Image, ImageStat
        img = Image.open(io.BytesIO(data))
        w, h = img.size
        if w * h > MAX_FACE_PIXELS:     # Stage 3: a tiny file can declare a huge picture (decompression bomb)
            return {"ok": False, "reason": "The photo is too large. Take it again with the camera."}
        if min(w, h) < 240:
            return {"ok": False, "reason": "The photo is too small. Use the camera, close up."}
        light = ImageStat.Stat(img.convert("L")).mean[0]
        if light < 45:
            return {"ok": False, "reason": "The photo is too dark. Face a window or a light."}
        if light > 235:
            return {"ok": False, "reason": "The photo is too bright. Move away from the light behind you."}
    except Exception:  # noqa: BLE001
        return {"ok": False, "reason": "This is not a photo we can read. Take it again with the camera."}
    try:
        res = face_model.recognize(db, ("face.jpg", data, ctype))
    except Exception:  # noqa: BLE001  (the model is down: keep the photo, check it again later)
        return {"ok": None, "reason": "The face check is not available just now; HR will check this photo."}
    faces = res.get("faces") or []
    if not faces:
        return {"ok": False, "reason": "No face found. Look straight at the camera, with your whole face in the frame."}
    if len(faces) > 1:
        return {"ok": False, "reason": "More than one face. Only you should be in the photo."}
    f = faces[0]
    box = f.get("box")
    if box and len(box) == 4 and (box[2] - box[0]) < 0.2 * w:
        return {"ok": False, "reason": "Your face is too small. Hold the phone closer."}
    live = f.get("liveness")
    if isinstance(live, dict) and live.get("real") is False:
        return {"ok": False, "reason": "This looks like a photo of a photo or a screen. Use your own face.",
                "liveness": live.get("score")}
    if f.get("recognised") and f.get("employee") and float(f.get("score") or 0) >= 0.6:
        who = f["employee"].get("name") or f.get("label")
        return {"ok": False, "matches": f.get("label"), "score": f.get("score"),
                "reason": f"This face is already registered here (as {who}). If that is you, tell HR."}
    return {"ok": True, "score": f.get("score"), "liveness": live.get("score") if isinstance(live, dict) else None}


def add_file(db: Session, c: Candidate, kind: str, slot: int | None, filename: str, data: bytes) -> CandidateFile:
    pb = get(db, c)
    section = "faces" if kind == "face" else "documents"
    if section not in enabled(db, c):
        raise HTTPException(409, "This part is not needed")
    _lock(pb, section)
    from app.services import joiner_documents
    if kind != "face" and kind not in DOC_KINDS and kind not in joiner_documents.keys(db, c):
        raise HTTPException(422, [_err("kind", "Unknown kind of document")])
    if kind == "face" and slot not in FACE_SLOTS:
        raise HTTPException(422, [_err("slot", "Face photo 1, 2 or 3")])
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 8 MB. Take the photo again, or send a smaller PDF.")
    if not data:
        raise HTTPException(422, [_err("file", "The file is empty")])
    ctype = _sniff(data)
    if ctype is None or (kind == "face" and ctype == "application/pdf"):
        raise HTTPException(415, "A photo (JPG, PNG, WebP)" + ("" if kind == "face" else " or a PDF") + ", please")
    check = face_check(db, data, ctype) if kind == "face" else None
    os.makedirs(FILES_DIR, exist_ok=True)
    stored = f"{c.id}-{kind}-{secrets.token_hex(8)}{'.pdf' if ctype == 'application/pdf' else '.jpg' if ctype == 'image/jpeg' else '.png' if ctype == 'image/png' else '.webp'}"
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(os.path.join(FILES_DIR, stored), data)
    # one file per kind (and per face slot): the new one replaces the old
    for old in db.query(CandidateFile).filter(CandidateFile.candidate_id == c.id, CandidateFile.kind == kind,
                                              CandidateFile.slot == slot if slot else CandidateFile.slot.is_(None)):
        _remove_stored(old)
        db.delete(old)
    f = CandidateFile(candidate_id=c.id, kind=kind, slot=slot, name=(filename or stored)[:120], stored=stored,
                      content_type=ctype, size=len(data), sha256=hashlib.sha256(data).hexdigest(), check=check)
    db.add(f)
    db.flush()
    if kind != "face":
        joiner_documents.on_upload(db, c, f)                  # Phase 5: the owed document is in
    upload_state(db, c, pb)
    db.commit()
    return f


def _remove_stored(f: CandidateFile) -> None:
    try:
        os.remove(os.path.join(FILES_DIR, os.path.basename(f.stored)))
    except OSError:
        pass


def remove_file(db: Session, c: Candidate, file_id: int) -> None:
    f = db.get(CandidateFile, file_id)
    if f is None or f.candidate_id != c.id:
        raise HTTPException(404, "File not found")
    pb = get(db, c)
    _lock(pb, "faces" if f.kind == "face" else "documents")
    _remove_stored(f)
    db.delete(f)
    db.flush()
    if f.kind != "face":
        from app.services import joiner_documents
        joiner_documents.on_removed(db, c, f.kind)
    upload_state(db, c, pb)
    db.commit()


def file_path(f: CandidateFile) -> str:
    return os.path.join(FILES_DIR, os.path.basename(f.stored))


# ─────────────────────────────────────────────────────────────── submitting and checking

def missing(db: Session, c: Candidate, pb: Preboarding) -> list[str]:
    return [k for k in enabled(db, c) if _state(pb, k)["status"] not in ("filled", "submitted", "verified")]


def submit(db: Session, c: Candidate) -> Preboarding:
    pb = get(db, c)
    gaps = missing(db, c, pb)
    if gaps:
        raise HTTPException(409, "Some parts are not finished yet: " + ", ".join(gaps))
    for k in enabled(db, c):
        if _state(pb, k)["status"] == "filled":
            _set_state(pb, k, status="submitted", note=None)
    pb.submitted_at = datetime.utcnow()
    if c.status == "accepted":
        c.status = "preboarding"
    db.commit()
    from app.services import candidates
    candidates._emit(db, "preboarding.submitted", c)
    _tell_hr(db, "Pre-boarding to check", f"{c.name} sent their details and documents.", c)
    return pb


def _tell_hr(db: Session, title: str, message: str, c: Candidate) -> None:
    from types import SimpleNamespace

    from app.services import org_scope
    from app.services.notification_service import notify
    joiner = SimpleNamespace(id=0, location=c.location, division_id=None)    # the HR covering the joiner's site
    for hr_id in org_scope.hr_covering(db, joiner):
        notify(db, hr_id, title=title, message=message, category="approval", link=f"/joiners/{c.id}", commit=False)
    db.commit()


def verify(db: Session, c: Candidate, key: str, user: Employee) -> Preboarding:
    pb = get(db, c)
    st = _state(pb, key)["status"]
    if st not in ("submitted", "filled"):
        raise HTTPException(409, f"There is nothing to check in this part yet ({st})")
    _set_state(pb, key, status="verified", note=None, by=user.id)
    if key == "documents":
        from app.services import joiner_documents
        joiner_documents.on_section(db, c, True)
    db.commit()
    check_ready(db, c)
    return pb


def send_back(db: Session, c: Candidate, key: str, note: str, user: Employee, base: str | None = None) -> Preboarding:
    from app.services import candidates, messaging
    if not (note or "").strip():
        raise HTTPException(422, [_err("note", "Say what to fix")])
    pb = get(db, c)
    _set_state(pb, key, status="returned", note=note.strip()[:300], by=user.id)
    if key == "documents":
        from app.services import joiner_documents
        joiner_documents.on_section(db, c, False, note.strip())
    if c.status == "ready":
        c.status, pb.ready_at = "preboarding", None
    db.commit()
    ent = candidates.entity_of(db, c)
    messaging.notify_phone(db, c.phone, ent.country if ent else None, "preboarding_fix", lang=c.language,
                           candidate_id=c.id, name=c.name.split(" ")[0], part=LABELS.get(key, key), note=note.strip()[:300])
    return pb


LABELS = {"personal": "Your details", "bank": "Bank account", "ids": "ID numbers", "nominees": "Nominees",
          "documents": "Documents", "faces": "Face photos", "consent": "Consent"}


def set_bgv(db: Session, c: Candidate, status: str, note: str | None, override: str | None, user: Employee,
            risk_owner_id: int | None = None, support: str | None = None) -> Preboarding:
    """The background check. 48 B2: going on without "clear" needs an HR Admin, a reason, a risk owner and a note or
    document; who and when is kept."""
    pb = get(db, c)
    override = " ".join((override or "").split())[:300] or None
    support = " ".join((support or "").split())[:500] or None
    info = old = pb.bgv_override_info or {}
    changed = bool(override) and status != "clear" and (
        not old or override != pb.bgv_override or (risk_owner_id and risk_owner_id != old.get("risk_owner_id"))
        or (support and support != old.get("note")))
    if changed:
        if (user.hr_role or "full") != "full" or user.hr_access_role_id:
            raise HTTPException(403, "Only an HR Admin with full access can go on without a clear background check")
        owner = db.get(Employee, risk_owner_id or old.get("risk_owner_id") or 0)
        support = support or old.get("note")
        problems = []
        if len(override) < 5:
            problems.append(_err("override", "Say why (5 letters or more)"))
        if owner is None or not owner.is_active:
            problems.append(_err("risk_owner_id", "Choose the person who owns this risk"))
        if not support and not pb.bgv_file:
            problems.append(_err("support_note", "Add a supporting note, or upload a document"))
        if problems:
            raise HTTPException(422, problems)
        info = {"by": user.id, "by_name": user.name, "at": datetime.utcnow().isoformat(timespec="seconds"),
                "risk_owner_id": owner.id, "risk_owner": owner.name, "note": support}
    pb.bgv_status, pb.bgv_note, pb.bgv_by, pb.bgv_at = status, (note or None), user.id, datetime.utcnow()
    pb.bgv_override, pb.bgv_override_info = (override, info or None) if override and status != "clear" else (None, None)
    db.commit()
    d = appointment_draft(c)
    if changed and d is not None and (d.terms.get("sign") or {}).get("status") == "waiting":
        from app.services import signatories                # told before they sign
        signatories.tell(db, d, user.id)
        db.commit()
    check_ready(db, c)
    return pb


def ensure_bgv(db: Session, c: Candidate) -> None:
    """48 B2: no appointment letter before the background check is clear, or an HR Admin recorded the override."""
    pb = get(db, c)
    if pb.bgv_status != "clear" and not (pb.bgv_override and pb.bgv_override_info):
        raise AppError(409, "The background check comes first. Mark it clear, or an HR Admin records why the letter can "
                            "go without it: the reason, a risk owner and a supporting note or document.", code="bgv_first")


def appointment(c: Candidate) -> Offer | None:
    """The letter the candidate has (sent or signed); not a draft."""
    rows = [o for o in c.offers if o.kind == "appointment" and o.status not in ("withdrawn", "draft")]
    return rows[-1] if rows else None


def appointment_draft(c: Candidate) -> Offer | None:
    """The letter being prepared: waiting for the company's signature, or signed and not sent yet."""
    rows = [o for o in c.offers if o.kind == "appointment" and o.status == "draft"]
    return rows[-1] if rows else None


def prepare_appointment(db: Session, c: Candidate, user: Employee, signatory_id: int | None = None) -> Offer:
    """The appointment letter from its template, with the offer's terms, for the chosen signatory to sign."""
    from app.services import candidates, signatories
    if c.status not in ("accepted", "preboarding", "ready"):
        raise HTTPException(409, f"{c.name} is {c.status}: the appointment letter comes after the offer is accepted")
    ensure_bgv(db, c)
    who = signatories.pick(db, c, user, signatory_id)
    t = {**candidates.terms_of(db, c), "ref_no": f"APT/{datetime.utcnow():%Y}/{c.id:05d}", "kind": "appointment"}
    ctx = _letter_context(db, c, t)
    if (c.employment_type or "") == "intern":                    # the internship letter, to sign
        ctx.update(candidates.internship_extras(c), letter_title=None, sign_online=True, accept_by=None)
    html = candidates.letter_html(candidates.letter_template(c, appointment=True), ctx)
    for o in c.offers:
        if o.kind == "appointment" and o.status == "draft":
            o.status = "withdrawn"
    o = Offer(candidate=c, kind="appointment", version=len([x for x in c.offers if x.kind == "appointment"]) + 1,
              status="draft", terms=t, html=html, html_sha256=candidates.sha(html), expires_at=link_expiry(c),
              created_by=user.id)
    db.add(o)
    db.flush()
    signatories.ask(db, o, user, who)
    db.commit()
    db.refresh(o)
    return o


def send_appointment(db: Session, c: Candidate, user: Employee, base: str) -> Offer:
    """The signed letter to the candidate, to sign in the pre-boarding link with the same code + typed name."""
    from app.services import candidates, messaging, signatories
    o = appointment_draft(c)
    if o is None:
        raise HTTPException(409, "Make the appointment letter first")
    if c.status not in ("accepted", "preboarding", "ready"):
        raise HTTPException(409, f"{c.name} is {c.status}: the appointment letter comes after the offer is accepted")
    ensure_bgv(db, c)
    signatories.ensure_signed(o)
    if any(o.terms.get(k) != v for k, v in candidates.terms_of(db, c).items()):
        raise HTTPException(409, "The joining day or the terms changed after this letter was made: make it again")
    for x in c.offers:
        if x.kind == "appointment" and x.status == "sent":
            x.status = "withdrawn"
    o.status, o.sent_at, o.sent_by, o.expires_at = "sent", datetime.utcnow(), user.id, link_expiry(c)
    db.commit()
    out = send_link(db, c, base, notify=False)                 # 28 R: one message, "your letter is ready"
    ent = candidates.entity_of(db, c)
    log = messaging.notify_phone(db, c.phone, ent.country if ent else None, "appointment_ready", lang=c.language,
                                 candidate_id=c.id, name=c.name.split(" ")[0], link=out["link"])
    o.terms = {**o.terms, "link_sent": log.status if log else "not sent"}
    db.commit()
    return o


def _letter_context(db: Session, c: Candidate, t: dict) -> dict:
    from app.core.config import settings
    from app.services import candidates
    monthly = (t["monthly_salary"] if t["pay_basis"] == "monthly" else
               (t["pay_rate"] or 0) * candidates.DAYS_PER_MONTH if t["pay_basis"] == "daily" else
               (t["pay_rate"] or 0) * candidates.HOURS_PER_MONTH if t["pay_basis"] == "hourly" else 0) or 0
    m = c.manager
    return {
        "currency": t["currency"], "currency_label": "Rs." if t["currency"] == "INR" else t["currency"],
        "company": {**org_scope.letterhead(candidates.entity_of(db, c)), "name": t["company"]},
        "employee": {"id": 0, "name": c.name, "email": c.email or "", "department": c.department,
                     "designation": c.designation, "monthly_salary": float(monthly),
                     "join_date": c.joining_date.strftime("%d %B %Y"), "phone": c.phone,
                     "employment_type": (c.employment_type or "full_time").replace("_", " ").title()},
        "manager_name": m.name if m else "HR Manager", "manager_designation": m.designation if m else "HR Department",
        "leave_balance": {}, "today": datetime.utcnow().strftime("%d %B %Y"),
        "ref_no": t["ref_no"], "message": "", "subject": "", "remarks": "",
        "note": "", "position": c.designation, **candidates.letter_extras(db, c, t, "online"),
        "start_date": c.joining_date.strftime("%d %B %Y"), "new_position": "", "effective_date": "",
        "revised_salary": "", "last_working_day": "",
    }


def sign_appointment(db: Session, l, full_name: str, ip: str | None, agent: str | None,
                     drawing: bytes | None = None) -> Offer:
    from app.services import candidates
    c = l.candidate
    o = appointment(c)
    if o is None or o.status != "sent":
        raise HTTPException(409, "There is no appointment letter to sign" if o is None else f"This letter is {o.status}")
    if candidates._norm(full_name) != candidates._norm(c.name):
        raise HTTPException(422, [_err("full_name", "Type your full name exactly as it is written on the letter.")])
    now = datetime.utcnow()
    sig = {"name": full_name.strip(), "at": now.isoformat(timespec="seconds"), "ip": ip, "agent": agent,
           "phone": candidates.mask(c.phone) if candidates.otp_required(db) else None,
           "verified_at": l.verified_at.isoformat(timespec="seconds") if l.verified_at else None}
    name, digest = candidates.signed_pdf(db, c, o, sig, drawing, "appointment")   # 28 O: drawn, sealed
    who, signed = o.terms.get("signatory"), o.terms.get("sign") or {}
    done = bool(who and signed.get("status") == "signed")       # 48 A5: the company signed before it was sent
    if done:
        sig.update(countersigned_by=who["person_id"], countersigned_name=who["name"], countersigned_at=signed["at"])
    o.status, o.decided_at, o.signature, o.pdf_file, o.pdf_sha256 = "accepted", now, sig, name, digest
    db.commit()
    _tell_hr(db, "Appointment letter signed", f"{c.name} signed the appointment letter"
             + ("." if done else ": countersign it."), c)
    if done:
        check_ready(db, c)
    candidates._emit(db, "appointment.signed", c, o)                # 28 P
    return o


def countersign(db: Session, c: Candidate, user: Employee, drawing: bytes | None = None) -> Offer:
    o = appointment(c)
    if o is None or o.status != "accepted":
        raise HTTPException(409, "The candidate has not signed the appointment letter yet")
    if (o.signature or {}).get("countersigned_by"):
        raise HTTPException(409, "Already countersigned")
    from app.services import candidates                   # 28 O: re-sealed with both signatures
    name, digest = candidates.countersigned_pdf(db, c, o, user.name, drawing)
    o.signature = {**(o.signature or {}), "countersigned_by": user.id, "countersigned_name": user.name,
                   "countersigned_at": datetime.utcnow().isoformat(timespec="seconds"),
                   "candidate_pdf": o.pdf_file, "candidate_pdf_sha256": o.pdf_sha256}
    o.pdf_file, o.pdf_sha256 = name, digest
    db.commit()
    check_ready(db, c)
    return o


def readiness(db: Session, c: Candidate, pb: Preboarding | None = None) -> dict:
    pb = pb or get(db, c, create=False)
    if pb is None:
        return {"ready": False, "sections": False, "bgv": False, "appointment": False, "todo": ["Pre-boarding not started"]}
    sections_ok = all(_state(pb, k)["status"] == "verified" for k in enabled(db, c))
    bgv_ok = pb.bgv_status == "clear" or bool(pb.bgv_override)
    a = appointment(c)
    appt_ok = bool(a and a.status == "accepted" and (a.signature or {}).get("countersigned_by"))
    from app.services import joiner_documents
    late = joiner_documents.blocking(db, c)                   # Phase 5: overdue, neither in nor waived
    unsigned = [r for r in joiner_documents.unsigned_forms(db, c) if r not in late]
    todo = []
    if not sections_ok:
        todo += [f"Check: {LABELS[k]}" for k in enabled(db, c) if _state(pb, k)["status"] != "verified"]
    todo += [f"Overdue: {r.label} (send it, or HR waives it)" for r in late]
    todo += [f"Sign: {r.label}" for r in unsigned]
    if not bgv_ok:
        todo.append("Background check: clear (or a reason to go ahead)")
    if not appt_ok:
        todo.append("Appointment letter: signed by the candidate and countersigned by HR" if a and a.status == "accepted"
                    else "Appointment letter: send and get it signed")
    return {"ready": sections_ok and bgv_ok and appt_ok and not late and not unsigned, "sections": sections_ok,
            "bgv": bgv_ok, "appointment": appt_ok, "documents_due": not late and not unsigned, "todo": todo}


def mark_ready_without_preboarding(db: Session, c: Candidate) -> None:
    """A conversion (an employee offered a new job, e.g. an intern): nothing to collect again."""
    from app.services import candidates
    c.status = "ready"
    pb = get(db, c)
    pb.ready_at = datetime.utcnow()
    db.commit()
    candidates._emit(db, "preboarding.verified", c)
    _tell_hr(db, "Ready to join", f"{c.name} accepted the job offer and is ready for {c.joining_date:%d %b %Y} "
             "(already an employee: no pre-boarding).", c)


def check_ready(db: Session, c: Candidate) -> bool:
    pb = get(db, c)
    r = readiness(db, c, pb)
    if r["ready"] and c.status in ("accepted", "preboarding"):
        c.status, pb.ready_at = "ready", datetime.utcnow()
        db.commit()
        from app.services import candidates
        candidates._emit(db, "preboarding.verified", c)
        _tell_hr(db, "Ready to join", f"{c.name} is ready for {c.joining_date:%d %b %Y}.", c)
        return True
    if not r["ready"] and c.status == "ready":
        c.status, pb.ready_at = "preboarding", None
        db.commit()
    return r["ready"]


# ─────────────────────────────────────────────────────────────── starting it

def link_expiry(c: Candidate) -> datetime:
    return datetime.combine(c.joining_date + timedelta(days=LINK_DAYS_AFTER_JOINING), datetime.min.time())


def extend_links(db: Session, c: Candidate) -> int:
    """After the joining day moves (postpone): the live pre-boarding link and an unsigned
    appointment letter stay open until 30 days after the new day. Returns how many changed;
    the caller commits."""
    from app.models.candidate import CandidateLink
    until = link_expiry(c)
    n = 0
    for l in db.query(CandidateLink).filter(CandidateLink.candidate_id == c.id, CandidateLink.purpose == "preboarding",
                                            CandidateLink.revoked_at.is_(None)):
        if l.expires_at < until:
            l.expires_at, n = until, n + 1
    a = appointment(c)
    if a is not None and a.status == "sent" and a.expires_at < until:
        a.expires_at, n = until, n + 1
    return n


def send_link(db: Session, c: Candidate, base: str, fresh: bool = False, notify: bool = True) -> dict:
    """The pre-boarding link by WhatsApp (and e-mail, §80 D6): the same link again (an old message keeps
    working), or with fresh=True a new one (the old one stops)."""
    from app.services import candidates, messaging
    if c.status not in ("accepted", "preboarding", "ready"):
        raise HTTPException(409, f"{c.name} is {c.status}: pre-boarding starts after the offer is accepted")
    get(db, c)
    from app.services import joiner_documents
    joiner_documents.build(db, c)                             # Phase 5: the documents owed, with due dates
    raw = None if fresh else candidates.live_token(db, c, "preboarding")
    raw = raw or candidates.new_link(db, c, "preboarding", None, link_expiry(c))
    db.commit()
    url = f"{base}/join/{raw}"
    if not notify:
        return {"link": url, "message": None, "email": None}
    ent = candidates.entity_of(db, c)
    log = messaging.notify_phone(db, c.phone, ent.country if ent else None, "preboarding_link", lang=c.language,
                                 candidate_id=c.id, name=c.name.split(" ")[0], link=url)
    from app.services import preboarding_mail
    return {"link": url, "message": log.status if log else "not sent", "email": preboarding_mail.send(db, c, url)}


def start(db: Session, c: Candidate, base: str) -> dict:
    """After the offer is accepted: the link, and the onboarding journey's early tasks."""
    out = send_link(db, c, base)
    try:
        from app.models.journey import Journey
        from app.services import journeys
        if not db.query(Journey.id).filter(Journey.candidate_id == c.id, Journey.status == "active").first():
            j = journeys.start(db, "onboarding", c, c.joining_date)
            out["journey_id"] = j.id
    except HTTPException as e:                                # no template fits: HR starts it by hand
        out["journey_error"] = e.detail
    return out
