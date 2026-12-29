"""
38 C: statutory leave presets HR adds per company with one click. Each is marked "Confirm with your advisor"
(the preset key stays on the type); every field can be changed after adding, like any HR type.

  India  maternity 26 weeks (12 from the third child, adoption, commissioning mother; 80 days worked in 12
         months), paternity and bereavement as company policy
  UAE    maternity 60 days (45 full + 15 half), paternity 5, bereavement 5 (spouse) / 3 (family)
  Saudi  maternity 12 weeks, paternity 3, bereavement 5, marriage 5, Hajj 10-15 days once (after 2 years)
  Jamaica  maternity 12 weeks (8 paid) after 52 weeks' service (§79)
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.leave import LeaveType
from app.services import leave_types

COUNTRIES = {"IN": "India", "AE": "United Arab Emirates", "SA": "Saudi Arabia", "JM": "Jamaica"}

MATERNITY = {"en": "Maternity Leave", "hi": "मातृत्व अवकाश", "ar": "إجازة أمومة", "mr": "प्रसूती रजा",
             "ta": "மகப்பேறு விடுப்பு", "te": "ప్రసూతి సెలవు", "kn": "ಹೆರಿಗೆ ರಜೆ", "bn": "মাতৃত্বকালীন ছুটি",
             "ml": "പ്രസവാവധി", "ur": "زچگی کی چھٹی"}
PATERNITY = {"en": "Paternity Leave", "hi": "पितृत्व अवकाश", "ar": "إجازة أبوة", "mr": "पितृत्व रजा",
             "ta": "தந்தைமை விடுப்பு", "te": "పితృత్వ సెలవు", "kn": "ಪಿತೃತ್ವ ರಜೆ", "bn": "পিতৃত্বকালীন ছুটি",
             "ml": "പിതൃത്വ അവധി", "ur": "پدری چھٹی"}
BEREAVEMENT = {"en": "Bereavement Leave", "hi": "शोक अवकाश", "ar": "إجازة حداد", "mr": "शोक रजा",
               "ta": "துக்க விடுப்பு", "te": "శోక సెలవు", "kn": "ಶೋಕ ರಜೆ", "bn": "শোক ছুটি", "ml": "വിയോഗ അവധി",
               "ur": "سوگ کی چھٹی"}
SPOUSE = {"en": "Spouse", "hi": "जीवनसाथी", "ar": "الزوج أو الزوجة", "mr": "जोडीदार", "ta": "வாழ்க்கைத் துணை",
          "te": "జీవిత భాగస్వామి", "kn": "ಸಂಗಾತಿ", "bn": "স্বামী বা স্ত্রী", "ml": "ജീവിതപങ്കാളി", "ur": "شریکِ حیات"}
FAMILY = {"en": "Family", "hi": "परिवार", "ar": "الأقارب", "mr": "कुटुंब", "ta": "குடும்பம்", "te": "కుటుంబం",
          "kn": "ಕುಟುಂಬ", "bn": "পরিবার", "ml": "കുടുംബം", "ur": "خاندان"}
MARRIAGE = {"en": "Marriage Leave", "hi": "विवाह अवकाश", "ar": "إجازة زواج", "mr": "विवाह रजा",
            "ta": "திருமண விடுப்பு", "te": "వివాహ సెలవు", "kn": "ವಿವಾಹ ರಜೆ", "bn": "বিবাহের ছুটি", "ml": "വിവാഹ അവധി",
            "ur": "شادی کی چھٹی"}
HAJJ = {"en": "Hajj Leave", "hi": "हज अवकाश", "ar": "إجازة الحج", "mr": "हज रजा", "ta": "ஹஜ் விடுப்பு",
        "te": "హజ్ సెలవు", "kn": "ಹಜ್ ರಜೆ", "bn": "হজের ছুটি", "ml": "ഹജ്ജ് അവധി", "ur": "حج کی چھٹی"}


def _with(names: dict, part: dict) -> dict:
    return {k: f"{v} ({part[k]})" for k, v in names.items()}


def _p(key, country, names, days, note, **rules) -> dict:
    base = {"kind": "per_event", "days": days, "day_basis": "working", "pay": "full", "over_balance": "refuse",
            "half_day_allowed": False, "holidays": "skipped"}
    return {"key": key, "country": country, "names": names, "note": note, "rules": {**base, **rules}}


PRESETS = [
    _p("maternity_in", "IN", MATERNITY, 182,
       "Maternity Benefit Act 1961 / Code on Social Security 2020: 26 weeks (up to 8 before the expected delivery); "
       "12 weeks from the third child, for adopting a child under 3 months and for a commissioning mother; 80 days "
       "worked in the 12 months before. Workers under ESI are paid by ESIC: set the pay to unpaid for them.",
       day_basis="calendar", gender="female", event="delivery", worked_days_12m=80, reduced_days=84, needs_hr=True,
       muster_code="ML"),
    _p("paternity_in", "IN", PATERNITY, 5,
       "No central law for private employers: company policy (5 working days is common).",
       gender="male", event="birth"),
    _p("bereave_in", "IN", BEREAVEMENT, 3,
       "No central law for private employers: company policy (3 working days is common).",
       event="death", muster_code="BL"),
    _p("maternity_ae", "AE", MATERNITY, 60,
       "UAE Labour Law (Federal Decree-Law 33 of 2021): 60 days, the first 45 at full pay and 15 at half pay.",
       day_basis="calendar", pay="half", pay_tiers=[{"days": 45, "share": 1}], gender="female", event="delivery",
       needs_hr=True, muster_code="ML"),
    _p("paternity_ae", "AE", PATERNITY, 5,
       "UAE Labour Law: parental leave of 5 working days within 6 months of the birth.",
       gender="male", event="birth"),
    _p("bereave_spouse_ae", "AE", _with(BEREAVEMENT, SPOUSE), 5,
       "UAE Labour Law: 5 days on the death of a husband or wife.", event="death", muster_code="BL"),
    _p("bereave_family_ae", "AE", _with(BEREAVEMENT, FAMILY), 3,
       "UAE Labour Law: 3 days on the death of a parent, child, brother, sister, grandchild or grandparent.",
       event="death", muster_code="BL"),
    _p("maternity_sa", "SA", MATERNITY, 84,
       "Saudi Labour Law (as amended in 2024): 12 weeks at full pay.",
       day_basis="calendar", gender="female", event="delivery", needs_hr=True, muster_code="ML"),
    _p("paternity_sa", "SA", PATERNITY, 3, "Saudi Labour Law: 3 days on the birth of a child.",
       gender="male", event="birth"),
    _p("bereave_sa", "SA", BEREAVEMENT, 5,
       "Saudi Labour Law: 5 days on the death of a spouse, a parent or grandparent, or a child.",
       event="death", muster_code="BL"),
    _p("marriage_sa", "SA", MARRIAGE, 5, "Saudi Labour Law: 5 days on the worker's own marriage.",
       event="marriage", muster_code="MRL"),
    _p("hajj_sa", "SA", HAJJ, 15,
       "Saudi Labour Law: 10 to 15 days with the Eid al-Adha holiday, once in service, after 2 years with the "
       "employer.", day_basis="calendar", min_service_days=730, times_per_service=1, needs_hr=True,
       muster_code="HJ"),
    _p("maternity_jm", "JM", MATERNITY, 84,
       "Maternity Leave Act 1979: 12 weeks, the first 8 at full pay, after 52 weeks' continuous service; up to 14 "
       "more unpaid weeks on a doctor's certificate.",
       day_basis="calendar", pay="unpaid", pay_tiers=[{"days": 56, "share": 1}], gender="female", event="delivery",
       min_service_days=364, needs_hr=True, muster_code="ML"),
]
BY_KEY = {p["key"]: p for p in PRESETS}


def _country_of(db: Session, entity_id: int | None) -> str | None:
    if not entity_id:
        return None
    from app.models.org import LegalEntity
    e = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == entity_id).first()
    return (e.country or "").upper() or None if e is not None else None


def _added(db: Session) -> dict[str, list]:
    """The presets added already: key -> [(entity_id, code, active)]."""
    out: dict[str, list] = {}
    for r in db.query(LeaveType).filter(LeaveType.preset.isnot(None)):
        out.setdefault(r.preset, []).append((r.entity_id, r.code, bool(r.active)))
    return out


def listing(db: Session) -> dict:
    added = _added(db)
    return {"presets": [{"key": p["key"], "country": p["country"], "country_name": COUNTRIES[p["country"]],
                         "name": p["names"]["en"], "names": p["names"], "note": p["note"], **p["rules"],
                         "added": [{"entity_id": e, "code": c, "active": a} for e, c, a in added.get(p["key"], [])]}
                        for p in PRESETS],
            "countries": COUNTRIES}


def _free_code(db: Session, key: str) -> str:
    taken = {c for (c,) in db.query(LeaveType.code)}
    if key not in taken:
        return key
    n = 2
    while f"{key}_{n}" in taken:
        n += 1
    return f"{key}_{n}"


def add(db: Session, user, key: str, entity_id: int | None, request=None) -> leave_types.LType:
    """Adds the preset as an HR type for one company (or all): checked like a type HR adds by hand."""
    p = BY_KEY.get(key or "")
    if p is None:
        raise HTTPException(404, "Preset not found")
    if any(e == (entity_id or None) and a for e, _, a in _added(db).get(key, [])):
        raise HTTPException(409, f"{p['names']['en']} ({COUNTRIES[p['country']]}) is added for this company already")
    country = _country_of(db, entity_id)
    if country and country != p["country"]:
        raise HTTPException(422, [{"loc": ["body", "entity_id"], "type": "value_error",
                                   "msg": f"This company is in {country}: pick a preset of its country"}])
    data = {"code": _free_code(db, key), "names": dict(p["names"]), "entity_id": entity_id, **p["rules"]}
    return leave_types.save(db, user, data, None, request, extra={"preset": key})
