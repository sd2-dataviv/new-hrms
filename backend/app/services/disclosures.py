"""
§80 D7: yearly disclosures (models/disclosure.py).

  access(user) / require(...)        "change" / "view" / None: full HR, or a custom HR role with the disclosures area
  clean_form / save_form / form_view HR's forms (questions, who, when)
  in_scope(db, form)                 the active people a form asks
  ask_now(db, hr, form, ...)         a request round now
  at_hire(db, emp)                   a joiner's on-joining forms (hiring.hire); run_daily catches anyone it missed
  run_daily(db, today)               yearly rounds on their day, joiners, reminders until done, HR told of overdue
  mine / submit                      the person's own (My Space)
  rounds / round_view / answer_view  HR: who answered, the overdue list, the answers (each view audited)
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.permissions import area_level, hr_role_of
from app.models.disclosure import AUDIENCES, QUESTION_KINDS, YEARLY, DisclosureAnswer, DisclosureForm, DisclosureRound
from app.models.employee import Employee

AREA = "disclosures"
MAX_QUESTIONS, MAX_COLUMNS, MAX_ROWS = 40, 8, 50
KEY = re.compile(r"^[a-z][a-z0-9_]{0,19}$")
JOIN_CATCH_UP_DAYS = 60                     # run_daily asks joiners of the last 60 days that at_hire missed

# The person's notifications, in their language (HR's title stays as written)
NOTES = {
    "en": ("A disclosure to fill: {title}", "Please fill it in by {date} under Disclosures.", "Reminder: {title}",
           "Your disclosure is due on {date}. Please fill it in under Disclosures.",
           "Your disclosure was due on {date}. Please fill it in now under Disclosures."),
    "hi": ("भरने के लिए एक घोषणा: {title}", "कृपया इसे {date} तक 'घोषणाएँ' में भरें।", "याद दिलाना: {title}",
           "आपकी घोषणा {date} तक भरनी है। कृपया इसे 'घोषणाएँ' में भरें।",
           "आपकी घोषणा {date} तक भरनी थी। कृपया इसे अभी 'घोषणाएँ' में भरें।"),
    "ar": ("إفصاح مطلوب تعبئته: {title}", "يرجى تعبئته قبل {date} في صفحة الإفصاحات.", "تذكير: {title}",
           "موعد إفصاحك {date}. يرجى تعبئته في صفحة الإفصاحات.",
           "كان موعد إفصاحك {date}. يرجى تعبئته الآن في صفحة الإفصاحات."),
    "mr": ("भरायचे एक प्रकटीकरण: {title}", "कृपया ते {date} पर्यंत 'प्रकटीकरणे' मध्ये भरा.", "आठवण: {title}",
           "तुमचे प्रकटीकरण {date} पर्यंत भरायचे आहे. कृपया ते 'प्रकटीकरणे' मध्ये भरा.",
           "तुमचे प्रकटीकरण {date} पर्यंत भरायचे होते. कृपया ते आता 'प्रकटीकरणे' मध्ये भरा."),
    "ta": ("நிரப்ப வேண்டிய வெளிப்படுத்தல்: {title}", "தயவுசெய்து {date}க்குள் 'வெளிப்படுத்தல்கள்' பக்கத்தில் நிரப்புங்கள்.",
           "நினைவூட்டல்: {title}",
           "உங்கள் வெளிப்படுத்தல் {date} அன்று நிரப்பப்பட வேண்டும். 'வெளிப்படுத்தல்கள்' பக்கத்தில் நிரப்புங்கள்.",
           "உங்கள் வெளிப்படுத்தல் {date} அன்றே நிரப்பப்பட்டிருக்க வேண்டும். இப்போதே 'வெளிப்படுத்தல்கள்' பக்கத்தில் நிரப்புங்கள்."),
    "te": ("నింపాల్సిన వెల్లడి: {title}", "దయచేసి {date} లోపు 'వెల్లడులు' పేజీలో నింపండి.", "గుర్తు చేస్తున్నాం: {title}",
           "మీ వెల్లడి గడువు {date}. దయచేసి 'వెల్లడులు' పేజీలో నింపండి.",
           "మీ వెల్లడి గడువు {date}తో ముగిసింది. దయచేసి ఇప్పుడే 'వెల్లడులు' పేజీలో నింపండి."),
    "kn": ("ಭರ್ತಿ ಮಾಡಬೇಕಾದ ಘೋಷಣೆ: {title}", "ದಯವಿಟ್ಟು {date} ಒಳಗೆ 'ಘೋಷಣೆಗಳು' ಪುಟದಲ್ಲಿ ಭರ್ತಿ ಮಾಡಿ.", "ಜ್ಞಾಪನೆ: {title}",
           "ನಿಮ್ಮ ಘೋಷಣೆಯ ಗಡುವು {date}. ದಯವಿಟ್ಟು 'ಘೋಷಣೆಗಳು' ಪುಟದಲ್ಲಿ ಭರ್ತಿ ಮಾಡಿ.",
           "ನಿಮ್ಮ ಘೋಷಣೆಯ ಗಡುವು {date} ಆಗಿತ್ತು. ದಯವಿಟ್ಟು ಈಗಲೇ 'ಘೋಷಣೆಗಳು' ಪುಟದಲ್ಲಿ ಭರ್ತಿ ಮಾಡಿ."),
    "bn": ("পূরণ করার জন্য একটি ঘোষণা: {title}", "অনুগ্রহ করে {date}-এর মধ্যে 'ঘোষণা' পাতায় পূরণ করুন।",
           "মনে করিয়ে দেওয়া: {title}", "আপনার ঘোষণার শেষ তারিখ {date}। অনুগ্রহ করে 'ঘোষণা' পাতায় পূরণ করুন।",
           "আপনার ঘোষণার শেষ তারিখ ছিল {date}। অনুগ্রহ করে এখনই 'ঘোষণা' পাতায় পূরণ করুন।"),
    "ml": ("പൂരിപ്പിക്കേണ്ട വെളിപ്പെടുത്തൽ: {title}", "ദയവായി {date}-നകം 'വെളിപ്പെടുത്തലുകൾ' പേജിൽ പൂരിപ്പിക്കുക.",
           "ഓർമ്മപ്പെടുത്തൽ: {title}",
           "നിങ്ങളുടെ വെളിപ്പെടുത്തലിന്റെ അവസാന തീയതി {date}. ദയവായി 'വെളിപ്പെടുത്തലുകൾ' പേജിൽ പൂരിപ്പിക്കുക.",
           "നിങ്ങളുടെ വെളിപ്പെടുത്തലിന്റെ അവസാന തീയതി {date} ആയിരുന്നു. ദയവായി ഇപ്പോൾത്തന്നെ 'വെളിപ്പെടുത്തലുകൾ' പേജിൽ പൂരിപ്പിക്കുക."),
    "ur": ("بھرنے کے لیے ایک انکشاف: {title}", "براہ کرم اسے {date} تک 'انکشافات' میں بھریں۔", "یاد دہانی: {title}",
           "آپ کا انکشاف {date} تک بھرنا ہے۔ براہ کرم اسے 'انکشافات' میں بھریں۔",
           "آپ کا انکشاف {date} تک بھرنا تھا۔ براہ کرم اسے ابھی 'انکشافات' میں بھریں۔"),
}


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) else "")


# ─────────────────────────────────────────────────────────────── who may see the answers

def access(user: Employee) -> str | None:
    """"change" for full HR (HR Head), a custom role's level in the disclosures area, else None (the other
    built-in sub-roles too: payroll, assistant and auditor do not see the answers)."""
    r = hr_role_of(user)
    if r == "full":
        return "change"
    if r == "custom":
        lv = area_level(user, AREA)
        return lv if lv in ("view", "change") else None
    return None


def require(db: Session, user: Employee, change: bool = False, request=None) -> None:
    lv = access(user)
    if lv == "change" or (lv == "view" and not change):
        return
    from app.services.audit_service import AUTHZ_DENIED, log_failure
    log_failure(db, AUTHZ_DENIED, user.id, request=request,
                details={"reason": "disclosures", "path": request.url.path if request else None, "change": change})
    raise HTTPException(403, "Disclosures are restricted: you need the Disclosures access (ask an HR Head)"
                        if not lv else "Your access to Disclosures is view only")


# ─────────────────────────────────────────────────────────────── forms

def _text(v, loc: list, lo: int, hi: int, label: str, required: bool = True) -> str | None:
    s = " ".join(str(v or "").split()) if loc[-1] != "intro" else str(v or "").strip()
    if not s:
        if required:
            raise _err(loc, f"{label} is needed")
        return None
    if len(s) < lo or len(s) > hi:
        raise _err(loc, f"{label}: {lo} to {hi} characters")
    return s


def clean_questions(raw, old: list | None = None) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise _err(["questions"], "Add at least one question")
    if len(raw) > MAX_QUESTIONS:
        raise _err(["questions"], f"Up to {MAX_QUESTIONS} questions")
    used, out, kinds = set(), [], {}
    known = {q.get("key") for q in (old or [])}
    for i, q in enumerate(raw):
        q = q if isinstance(q, dict) else {}
        kind = q.get("kind")
        if kind not in QUESTION_KINDS:
            raise _err(["questions", i, "kind"], "Yes / no, text or a table")
        key = str(q.get("key") or "").strip().lower()
        if not KEY.match(key) or key in used:
            key = next(f"q{n}" for n in range(1, 999) if f"q{n}" not in used and f"q{n}" not in known)
        used.add(key)
        item = {"key": key, "kind": kind, "text": _text(q.get("text"), ["questions", i, "text"], 3, 500, "The question"),
                "help": _text(q.get("help"), ["questions", i, "help"], 1, 300, "The help", required=False),
                "required": q.get("required") is not False}
        if kind == "table":
            cols = q.get("columns") if isinstance(q.get("columns"), list) else []
            cols = [" ".join(str(c or "").split())[:60] for c in cols]
            cols = [c for c in cols if c]
            if not cols or len(cols) > MAX_COLUMNS:
                raise _err(["questions", i, "columns"], f"Name 1 to {MAX_COLUMNS} columns, e.g. Name, Relationship")
            item["columns"] = cols
        when = str(q.get("when_yes") or "").strip()
        if when:
            if kinds.get(when) != "yes_no":
                raise _err(["questions", i, "when_yes"], "Only after an earlier yes / no question")
            item["when_yes"] = when
        kinds[key] = kind
        out.append(item)
    return out


def _clean_people(db: Session, raw) -> list[int]:
    ids = sorted({int(x) for x in (raw or []) if isinstance(x, int) or (isinstance(x, str) and x.isdigit())})
    if not ids:
        raise _err(["people"], "Pick the people")
    have = {i for (i,) in db.query(Employee.id).filter(Employee.id.in_(ids))}
    if set(ids) - have:
        raise _err(["people"], "Pick people from the list")
    return ids


def save_form(db: Session, hr: Employee, data: dict, form: DisclosureForm | None = None, request=None) -> DisclosureForm:
    from app.services import org_scope
    from app.services.audit_service import log_action
    before = form_view(db, form, counts=False) if form is not None else None
    title = _text(data.get("title", form.title if form else None), ["title"], 3, 160, "A title")
    intro = _text(data.get("intro", form.intro if form else None), ["intro"], 1, 4000, "The introduction",
                  required=False)
    questions = clean_questions(data.get("questions", form.questions if form else None), form.questions if form else None)
    audience = data.get("audience", form.audience if form else "everyone")
    if audience not in AUDIENCES:
        raise _err(["audience"], "Everyone, a grade level and above, or named people")
    min_level = data.get("min_level", form.min_level if form else None)
    if audience == "level":
        if isinstance(min_level, bool) or not isinstance(min_level, int) or not 0 <= min_level <= 99:
            raise _err(["min_level"], "A grade level from 0 to 99")
    else:
        min_level = None
    people = _clean_people(db, data.get("people", form.people if form else [])) if audience == "people" else []
    yearly = data.get("yearly", form.yearly if form else "none")
    if yearly not in YEARLY:
        raise _err(["yearly"], "None, a date each year, or the first business day of a month")
    month = data.get("yearly_month", form.yearly_month if form else None)
    day = data.get("yearly_day", form.yearly_day if form else None)
    if yearly != "none" and (isinstance(month, bool) or not isinstance(month, int) or not 1 <= month <= 12):
        raise _err(["yearly_month"], "Pick the month")
    if yearly == "date" and (isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 31):
        raise _err(["yearly_day"], "A day from 1 to 31")
    month = month if yearly != "none" else None
    day = day if yearly == "date" else None
    on_joining = bool(data.get("on_joining", form.on_joining if form else False))
    due_days = data.get("due_days", form.due_days if form else 14)
    remind = data.get("remind_days", form.remind_days if form else 3)
    if isinstance(due_days, bool) or not isinstance(due_days, int) or not 1 <= due_days <= 90:
        raise _err(["due_days"], "1 to 90 days")
    if isinstance(remind, bool) or not isinstance(remind, int) or not 1 <= remind <= 30:
        raise _err(["remind_days"], "Every 1 to 30 days")
    entity_id = data.get("entity_id", form.entity_id if form else None)
    if entity_id is not None or org_scope.current(db) is not None:
        entity_id = org_scope.ensure_entity(db, entity_id)
    if entity_id is not None:
        from app.models.org import LegalEntity
        if db.get(LegalEntity, entity_id) is None:
            raise _err(["entity_id"], "Pick a company from the list")
    if form is None:
        form = DisclosureForm(created_by=hr.id)
        db.add(form)
    form.title, form.intro, form.questions = title, intro, questions
    form.audience, form.min_level, form.people = audience, min_level, people
    form.on_joining, form.yearly, form.yearly_month, form.yearly_day = on_joining, yearly, month, day
    form.due_days, form.remind_days, form.entity_id = due_days, remind, entity_id
    if "is_active" in data and data["is_active"] is not None:
        form.is_active = bool(data["is_active"])
    db.commit()
    db.refresh(form)
    log_action(db, "disclosure_form_saved", hr.id, {"before": before, "after": form_view(db, form, counts=False)},
               request=request, resource_type="disclosure_form", resource_id=form.id)
    return form


# §82: the client's two yearly disclosures, as starting points (HR's editor and scripts/sop_settings.py use them)
SOP_TEMPLATES = [
    {"id": "related", "title": "Related-Party Transactions Disclosure",
     "intro": "Each year, and when you join, tell us about any business between the company and you, your close family "
              "or businesses you are connected with. Tell HR at once if something changes during the year.",
     "questions": [
         {"key": "rp_any", "kind": "yes_no", "text": "Do you, or a close family member, have any business dealings with "
                                                     "the company (as a supplier, customer, contractor or landlord)?"},
         {"key": "rp_list", "kind": "table", "text": "List each dealing", "when_yes": "rp_any",
          "columns": ["Related person or business", "Relationship to you", "Nature of the transaction",
                      "Approximate value"]},
         {"key": "rp_director", "kind": "yes_no", "text": "Are you, or a close family member, a director or partner of a "
                                                          "business that deals with the company?"},
         {"key": "rp_dir_list", "kind": "table", "text": "List those businesses", "when_yes": "rp_director",
          "columns": ["Business", "Position held", "Since"]},
         {"key": "rp_other", "kind": "text", "text": "Anything else you should disclose", "required": False}]},
    {"id": "connected", "title": "Stock Exchange Connected Party Disclosure",
     "intro": "The stock exchange rules ask us to keep a list of connected parties and their dealings in the company's "
              "shares. Connected parties are your spouse, children, parents, brothers and sisters, and companies you "
              "control.",
     "questions": [
         {"key": "cp_shares", "kind": "yes_no", "text": "Do you or your connected parties hold shares in the company?"},
         {"key": "cp_list", "kind": "table", "text": "List the holdings", "when_yes": "cp_shares",
          "columns": ["Name", "Relationship to you", "Number of shares", "Held through (broker or account)"]},
         {"key": "cp_trades", "kind": "yes_no", "text": "Did you or your connected parties buy or sell the company's "
                                                        "shares in the last 12 months?"},
         {"key": "cp_trade_list", "kind": "table", "text": "List the trades", "when_yes": "cp_trades",
          "columns": ["Name", "Date", "Bought or sold", "Number of shares"]},
         {"key": "cp_other", "kind": "text", "text": "Anything else you should disclose", "required": False}]},
]


def meta(db: Session) -> dict:
    """For HR's form editor: the grade levels in use (with their grades' names) and the companies."""
    from app.models.job import PayGrade
    from app.models.org import LegalEntity
    from app.services import org_scope
    levels: dict[int, list[str]] = {}
    for g in db.query(PayGrade).filter(PayGrade.is_active == True, PayGrade.level.isnot(None)).order_by(PayGrade.name):  # noqa: E712
        levels.setdefault(g.level, []).append(g.name)
    ents = org_scope.visible_entity_ids(db)
    entities = [{"id": e.id, "name": e.name} for e in db.query(LegalEntity).filter(LegalEntity.is_active == True)  # noqa: E712
                .order_by(LegalEntity.name) if ents is None or e.id in ents]
    return {"levels": [{"level": lv, "grades": names} for lv, names in sorted(levels.items())], "entities": entities,
            "scoped": ents is not None, "templates": SOP_TEMPLATES}


def visible_forms(db: Session) -> list[DisclosureForm]:
    """Every form; a scoped HR head sees the all-company ones and their companies'."""
    from app.services import org_scope
    q = db.query(DisclosureForm)
    ents = org_scope.visible_entity_ids(db)
    rows = q.order_by(DisclosureForm.is_active.desc(), DisclosureForm.title).all()
    return [f for f in rows if ents is None or f.entity_id is None or f.entity_id in ents]


def get_form(db: Session, form_id: int) -> DisclosureForm:
    f = next((x for x in visible_forms(db) if x.id == form_id), None)
    if f is None:
        raise HTTPException(404, "Disclosure form not found")
    return f


def form_view(db: Session, f: DisclosureForm | None, counts: bool = True) -> dict | None:
    if f is None:
        return None
    out = {"id": f.id, "entity_id": f.entity_id, "title": f.title, "intro": f.intro, "questions": f.questions or [],
           "audience": f.audience, "min_level": f.min_level, "people": f.people or [], "on_joining": f.on_joining,
           "yearly": f.yearly, "yearly_month": f.yearly_month, "yearly_day": f.yearly_day, "due_days": f.due_days,
           "remind_days": f.remind_days, "is_active": f.is_active}
    if f.people:
        out["people_view"] = [{"id": e.id, "name": e.name, "employee_code": e.employee_code}
                              for e in db.query(Employee).filter(Employee.id.in_(f.people)).order_by(Employee.name)]
    if counts:
        out["in_scope"] = len(in_scope(db, f))
        nxt = next_yearly(db, f, date.today())
        out["next_yearly"] = nxt.isoformat() if nxt else None
        out["rounds"] = db.query(DisclosureRound.id).filter(DisclosureRound.form_id == f.id).count()
        out["pending"] = (db.query(DisclosureAnswer.id).join(Employee, Employee.id == DisclosureAnswer.employee_id)
                          .filter(DisclosureAnswer.form_id == f.id, DisclosureAnswer.status == "pending",
                                  Employee.is_active == True).count())  # noqa: E712
    return out


# ─────────────────────────────────────────────────────────────── who and when

def _entity_id(db: Session, e: Employee, cache: dict) -> int | None:
    from app.services import org_scope
    if e.location_id not in cache:
        ent = org_scope.entity_of(db, e)
        cache[e.location_id] = ent.id if ent else None
    return cache[e.location_id]


def in_scope(db: Session, f: DisclosureForm, only: list[int] | None = None) -> list[Employee]:
    """The active people the form asks: everyone, a grade level and above (people with no grade or no level are
    left out), or the named people; of its company when it has one."""
    from app.models.job import PayGrade
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if f.audience == "people":
        q = q.filter(Employee.id.in_(f.people or [-1]))
    elif f.audience == "level":
        if f.min_level is None:
            return []
        grades = [i for (i,) in db.query(PayGrade.id).filter(PayGrade.level.isnot(None), PayGrade.level >= f.min_level)]
        q = q.filter(Employee.grade_id.in_(grades or [-1]))
    if only is not None:
        q = q.filter(Employee.id.in_(only or [-1]))
    people = q.order_by(Employee.name).all()
    if f.entity_id:
        cache: dict = {}
        people = [e for e in people if _entity_id(db, e, cache) == f.entity_id]
    return people


def first_business_day(db: Session, year: int, month: int, entity_id: int | None) -> date:
    """The month's first day that is not the company's weekend day or a company-wide holiday."""
    from app.services import org_scope
    from app.services.attendance_status import is_off_day
    if entity_id is None:
        ent = org_scope.default_entity(db)
        entity_id = ent.id if ent else None
    d = date(year, month, 1)
    for _ in range(20):
        if not is_off_day(db, d, entity_id, None):
            return d
        d += timedelta(days=1)
    return date(year, month, 1)


def yearly_on(db: Session, f: DisclosureForm, year: int) -> date | None:
    if f.yearly == "date" and f.yearly_month and f.yearly_day:
        return date(year, f.yearly_month, min(f.yearly_day, calendar.monthrange(year, f.yearly_month)[1]))
    if f.yearly == "first_business_day" and f.yearly_month:
        return first_business_day(db, year, f.yearly_month, f.entity_id)
    return None


def next_yearly(db: Session, f: DisclosureForm, today: date) -> date | None:
    """The next yearly asking on or after today (this year's if it is still to come or not yet opened)."""
    if not f.is_active or f.yearly == "none":
        return None
    for y in (today.year, today.year + 1):
        d = yearly_on(db, f, y)
        if d is not None and d >= today:
            return d
        if d is not None and d >= f.created_at.date() and not _round(db, f, f"yearly-{y}"):
            return d
    return None


# ─────────────────────────────────────────────────────────────── asking

def _round(db: Session, f: DisclosureForm, key: str) -> DisclosureRound | None:
    return (db.query(DisclosureRound).execution_options(skip_scope=True)
            .filter(DisclosureRound.form_id == f.id, DisclosureRound.key == key).first())


def _open_round(db: Session, f: DisclosureForm, kind: str, key: str, today: date, by: int | None = None,
                note: str | None = None) -> DisclosureRound:
    r = _round(db, f, key)
    if r is None:
        r = DisclosureRound(form_id=f.id, kind=kind, key=key, title=f.title, opened_on=today,
                            due_on=None if kind == "joining" else today + timedelta(days=f.due_days),
                            note=note, opened_by=by)
        db.add(r)
        db.flush()
    return r


def _day(d: date, lang: str) -> str:
    from app.services import messaging
    return messaging.local_months(f"{d:%d %b %Y}", lang)


def _tell(db: Session, a: DisclosureAnswer, title: str, first: bool, today: date) -> None:
    from app.services.notification_service import notify
    emp = a.employee or db.get(Employee, a.employee_id)
    lang = emp.language if emp is not None and emp.language in NOTES else "en"
    n = NOTES[lang]
    date_text = _day(a.due_on, lang)
    if first:
        t, x = n[0], n[1]
    else:
        t, x = n[2], (n[4] if a.due_on < today else n[3])
    notify(db, a.employee_id, title=t.replace("{title}", title), message=x.replace("{date}", date_text),
           category="task", link="/disclosures", commit=False)
    a.reminded_at = datetime.utcnow()
    if not first:
        a.reminders = (a.reminders or 0) + 1


def _ask(db: Session, r: DisclosureRound, f: DisclosureForm, people: list[Employee], due_on: date | None,
         today: date, tell: bool = True) -> int:
    have = {i for (i,) in db.query(DisclosureAnswer.employee_id).execution_options(skip_scope=True)
            .filter(DisclosureAnswer.round_id == r.id)}
    n = 0
    for e in people:
        if e.id in have:
            continue
        a = DisclosureAnswer(round_id=r.id, form_id=f.id, employee_id=e.id, status="pending",
                             due_on=due_on or r.due_on or today + timedelta(days=f.due_days))
        a.employee = e
        db.add(a)
        db.flush()
        if tell:                                             # else the next hourly run tells them
            _tell(db, a, f.title, True, today)
        n += 1
    return n


def ask_now(db: Session, hr: Employee, f: DisclosureForm, only: list[int] | None = None, note: str | None = None,
            request=None) -> dict:
    """HR asks now: the form's people (or some of them)."""
    from app.services.audit_service import log_action
    if not f.is_active:
        raise HTTPException(409, "This form is switched off: switch it on first")
    people = in_scope(db, f, only)
    if not people:
        raise _err(["employee_ids"] if only else ["audience"], "Nobody in this form's scope to ask")
    today = date.today()
    n_req = (db.query(DisclosureRound.id).filter(DisclosureRound.form_id == f.id, DisclosureRound.kind == "request")
             .count())
    r = _open_round(db, f, "request", f"request-{n_req + 1}", today, by=hr.id,
                    note=(" ".join(str(note or "").split())[:500] or None))
    n = _ask(db, r, f, people, None, today)
    db.commit()
    log_action(db, "disclosure_round_opened", hr.id, {"form_id": f.id, "round_id": r.id, "kind": "request",
                                                      "asked": n, "by": "hr"},
               request=request, resource_type="disclosure_round", resource_id=r.id)
    return {"round_id": r.id, "asked": n}


def _asked_on_joining(db: Session, f: DisclosureForm, ids: list[int]) -> set[int]:
    return {i for (i,) in db.query(DisclosureAnswer.employee_id).execution_options(skip_scope=True)
            .join(DisclosureRound, DisclosureRound.id == DisclosureAnswer.round_id)
            .filter(DisclosureAnswer.form_id == f.id, DisclosureAnswer.employee_id.in_(ids or [-1]),
                    DisclosureRound.kind == "joining")}


def _ask_joiners(db: Session, f: DisclosureForm, people: list[Employee], today: date, tell: bool = True) -> int:
    """The form's on-joining round of the year for these joiners, once each (answered within due_days of joining)."""
    done = _asked_on_joining(db, f, [e.id for e in people])
    fit = in_scope(db, f, [e.id for e in people if e.id not in done]) if len(done) < len(people) else []
    n = 0
    for e in fit:
        start = max(e.join_date.date() if e.join_date else today, today)
        r = _open_round(db, f, "joining", f"joining-{start.year}", today)
        n += _ask(db, r, f, [e], start + timedelta(days=f.due_days), today, tell)
    return n


def _active_forms(db: Session):
    return db.query(DisclosureForm).execution_options(skip_scope=True).filter(DisclosureForm.is_active == True)  # noqa: E712


def at_hire(db: Session, emp: Employee) -> int:
    """Day 1: the on-joining forms that fit the new employee (told by the next hourly run). Never stops a hire;
    the caller commits."""
    n = 0
    db.flush()
    try:
        with db.begin_nested():
            for f in _active_forms(db).filter(DisclosureForm.on_joining == True):  # noqa: E712
                n += _ask_joiners(db, f, [emp], date.today(), tell=False)
    except Exception as err:  # noqa: BLE001
        print(f"[DISCLOSURES] on-joining forms for employee {emp.id} not asked: {err}")
        return 0
    return n


def run_daily(db: Session, today: date | None = None) -> dict:
    """Hourly-safe: a yearly round opens once on its day, joiners at_hire missed are asked, a reminder every
    remind_days until done, HR is told once about each new overdue answer."""
    from app.services.audit_service import log_action
    today = today or date.today()
    out = {"rounds": 0, "asked": 0, "reminders": 0, "overdue_told": 0}
    for f in _active_forms(db).all():
        try:
            if f.yearly != "none":
                d = yearly_on(db, f, today.year)
                key = f"yearly-{today.year}"
                if d is not None and d <= today and d >= f.created_at.date() and _round(db, f, key) is None:
                    r = _open_round(db, f, "yearly", key, today)
                    n = _ask(db, r, f, in_scope(db, f), None, today)
                    db.commit()
                    log_action(db, "disclosure_round_opened", None, {"form_id": f.id, "round_id": r.id, "kind": "yearly",
                                                                     "asked": n, "by": "schedule"},
                               resource_type="disclosure_round", resource_id=r.id)
                    out["rounds"] += 1
                    out["asked"] += n
            if f.on_joining:
                since = max(f.created_at.date(), today - timedelta(days=JOIN_CATCH_UP_DAYS))
                joiners = (db.query(Employee).execution_options(skip_scope=True)
                           .filter(Employee.is_active == True, Employee.join_date.isnot(None),  # noqa: E712
                                   Employee.join_date >= datetime.combine(since, datetime.min.time()),
                                   Employee.join_date < datetime.combine(today + timedelta(days=1), datetime.min.time()))
                           .all())
                out["asked"] += _ask_joiners(db, f, joiners, today) if joiners else 0
                db.commit()
        except Exception as err:  # noqa: BLE001  (one form never stops the rest)
            db.rollback()
            print(f"[DISCLOSURES] form {f.id}: {err}")
    for key, fn in (("reminders", _remind), ("overdue_told", _tell_hr_overdue)):
        try:
            out[key] = fn(db, today)
        except Exception as err:  # noqa: BLE001  (the next run tries again)
            db.rollback()
            print(f"[DISCLOSURES] {key}: {err}")
    return out


def _pending(db: Session, *criteria):
    return (db.query(DisclosureAnswer).execution_options(skip_scope=True)
            .join(Employee, Employee.id == DisclosureAnswer.employee_id)
            .join(DisclosureForm, DisclosureForm.id == DisclosureAnswer.form_id)
            .filter(DisclosureAnswer.status == "pending", Employee.is_active == True, *criteria))  # noqa: E712


def _remind(db: Session, today: date, only_round: int | None = None, force: bool = False) -> int:
    now = datetime.utcnow()
    n = 0
    crit = [DisclosureAnswer.round_id == only_round] if only_round else [DisclosureForm.is_active == True]  # noqa: E712
    for a in _pending(db, *crit).all():
        f = db.get(DisclosureForm, a.form_id)
        if a.reminded_at is None:                            # asked at hire: told now
            _tell(db, a, f.title, True, today)
        elif force or a.reminded_at <= now - timedelta(days=f.remind_days or 3):
            _tell(db, a, f.title, False, today)
            n += 1
    db.commit()
    return n


def _tell_hr_overdue(db: Session, today: date) -> int:
    """Once per overdue answer: the HR people with Disclosures access who cover the person, per round."""
    from app.models.workflow import ApprovalReminder
    from app.services import org_scope
    from app.services.notification_service import notify
    told = {i for (i,) in db.query(ApprovalReminder.item_id).filter(ApprovalReminder.kind == "disclosure_overdue")}
    new = [a for a in _pending(db, DisclosureAnswer.due_on < today, DisclosureForm.is_active == True).all()  # noqa: E712
           if a.id not in told]
    if not new:
        return 0
    per: dict[tuple[int, int], list[DisclosureAnswer]] = {}
    seen: dict[tuple, list[int]] = {}
    for a in new:
        emp = a.employee
        where = (emp.location_id, getattr(emp, "division_id", None), getattr(emp, "department_id", None))
        if where not in seen:
            from types import SimpleNamespace
            stand_in = SimpleNamespace(id=0, location=emp.location, location_id=where[0], division_id=where[1],
                                       department_id=where[2])
            seen[where] = [h for h in org_scope.hr_covering(db, stand_in) if access(db.get(Employee, h))]
        for hid in seen[where]:
            if hid != emp.id:
                per.setdefault((hid, a.round_id), []).append(a)
        db.add(ApprovalReminder(kind="disclosure_overdue", item_id=a.id, level=1))
    for (hid, rid), rows in per.items():
        r = db.get(DisclosureRound, rid)
        names = ", ".join(x.employee.name for x in rows[:5]) + (f" and {len(rows) - 5} more" if len(rows) > 5 else "")
        notify(db, hid, title=f"Disclosures overdue: {r.title}", message=f"Not answered by the due date: {names}",
               category="task", link=f"/disclosures/admin?round={rid}", commit=False)
    db.commit()
    return len(new)


def remind_round(db: Session, hr: Employee, r: DisclosureRound, request=None) -> int:
    from app.services.audit_service import log_action
    n = _remind(db, date.today(), only_round=r.id, force=True)
    log_action(db, "disclosure_reminded", hr.id, {"round_id": r.id, "reminded": n}, request=request,
               resource_type="disclosure_round", resource_id=r.id)
    return n


# ─────────────────────────────────────────────────────────────── the person's own

def _questions_for(a: DisclosureAnswer) -> list[dict]:
    if a.status == "submitted" and a.questions:
        return a.questions
    f = a.round.form if a.round is not None else None
    return (f.questions if f is not None else None) or []


def mine(db: Session, user: Employee) -> dict:
    today = date.today()
    rows = (db.query(DisclosureAnswer).execution_options(skip_scope=True)
            .filter(DisclosureAnswer.employee_id == user.id)
            .order_by(DisclosureAnswer.status, DisclosureAnswer.due_on, DisclosureAnswer.id.desc()).all())
    out = {"pending": [], "done": []}
    for a in rows:
        r = a.round
        f = r.form if r is not None else None
        item = {"id": a.id, "title": (f.title if a.status == "pending" and f else r.title) if r else "",
                "intro": f.intro if f else None, "kind": r.kind if r else None, "note": r.note if r else None,
                "due_on": a.due_on.isoformat(), "overdue": a.status == "pending" and a.due_on < today,
                "status": a.status, "submitted_at": _iso(a.submitted_at), "questions": _questions_for(a)}
        if a.status == "submitted":
            item["answers"] = a.answers or {}
            out["done"].append(item)
        elif f is not None and f.is_active:
            out["pending"].append(item)
    return out


def pending_count(db: Session, user: Employee) -> int:
    return (db.query(DisclosureAnswer.id).execution_options(skip_scope=True)
            .join(DisclosureForm, DisclosureForm.id == DisclosureAnswer.form_id)
            .filter(DisclosureAnswer.employee_id == user.id, DisclosureAnswer.status == "pending",
                    DisclosureForm.is_active == True).count())  # noqa: E712


def clean_answers(questions: list[dict], raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {}
    for q in questions:
        k, kind = q["key"], q["kind"]
        if q.get("when_yes") and out.get(q["when_yes"]) is not True:
            continue                                         # only asked after a "yes"
        v = raw.get(k)
        if kind == "yes_no":
            if v not in (True, False):
                if q.get("required", True):
                    raise _err(["answers", k], "Choose yes or no")
                continue
            out[k] = v
        elif kind == "text":
            s = str(v or "").strip()
            if len(s) > 2000:
                raise _err(["answers", k], "Up to 2000 characters")
            if not s:
                if q.get("required", True):
                    raise _err(["answers", k], "Write your answer")
                continue
            out[k] = s
        else:
            cols = q.get("columns") or []
            rows = v if isinstance(v, list) else []
            clean = []
            for i, row in enumerate(rows):
                cells = [str(c or "").strip()[:300] for c in (row if isinstance(row, list) else [])][:len(cols)]
                cells += [""] * (len(cols) - len(cells))
                if any(cells):
                    clean.append(cells)
            if len(clean) > MAX_ROWS:
                raise _err(["answers", k], f"Up to {MAX_ROWS} rows")
            if not clean:
                if q.get("required", True):
                    raise _err(["answers", k], "Add at least one row")
                continue
            out[k] = clean
    return out


def submit(db: Session, user: Employee, answer_id: int, raw, request=None) -> DisclosureAnswer:
    from app.services.audit_service import log_action
    a = (db.query(DisclosureAnswer).execution_options(skip_scope=True)
         .filter(DisclosureAnswer.id == answer_id, DisclosureAnswer.employee_id == user.id).first())
    if a is None:
        raise HTTPException(404, "Disclosure not found")
    if a.status == "submitted":
        raise HTTPException(409, "You have already sent this disclosure. Ask HR if something changed.")
    f = a.round.form if a.round is not None else None
    if f is None or not f.is_active:
        raise HTTPException(409, "This disclosure is no longer asked for")
    qs = f.questions or []
    a.answers = clean_answers(qs, raw)
    a.questions, a.status, a.submitted_at = qs, "submitted", datetime.utcnow()
    db.commit()
    log_action(db, "disclosure_submitted", user.id, {"answer_id": a.id, "round_id": a.round_id, "form_id": a.form_id,
                                                     "late": a.due_on < date.today()},
               request=request, resource_type="disclosure_answer", resource_id=a.id)
    return a


# ─────────────────────────────────────────────────────────────── HR: rounds and answers

def _counts(db: Session, round_ids: list[int], today: date) -> dict[int, dict]:
    out = {rid: {"asked": 0, "submitted": 0, "pending": 0, "overdue": 0} for rid in round_ids}
    if not round_ids:
        return out
    q = (db.query(DisclosureAnswer.round_id, DisclosureAnswer.status, DisclosureAnswer.due_on)
         .join(Employee, Employee.id == DisclosureAnswer.employee_id)
         .filter(DisclosureAnswer.round_id.in_(round_ids)))
    for rid, status, due in q:
        c = out[rid]
        c["asked"] += 1
        if status == "submitted":
            c["submitted"] += 1
        else:
            c["pending"] += 1
            c["overdue"] += 1 if due < today else 0
    return out


def rounds(db: Session, form_id: int | None = None) -> list[dict]:
    forms = {f.id: f for f in visible_forms(db)}
    q = db.query(DisclosureRound).filter(DisclosureRound.form_id.in_(list(forms) or [-1]))
    if form_id:
        q = q.filter(DisclosureRound.form_id == form_id)
    rows = q.order_by(DisclosureRound.opened_on.desc(), DisclosureRound.id.desc()).limit(200).all()
    counts = _counts(db, [r.id for r in rows], date.today())
    return [{**_round_head(r), **counts[r.id]} for r in rows]


def _round_head(r: DisclosureRound) -> dict:
    return {"id": r.id, "form_id": r.form_id, "kind": r.kind, "key": r.key, "title": r.title,
            "opened_on": r.opened_on.isoformat(), "due_on": r.due_on.isoformat() if r.due_on else None, "note": r.note}


def get_round(db: Session, rid: int) -> DisclosureRound:
    r = db.get(DisclosureRound, rid)
    if r is None or r.form_id not in {f.id for f in visible_forms(db)}:
        raise HTTPException(404, "Round not found")
    return r


def round_view(db: Session, r: DisclosureRound) -> dict:
    """Each person asked (a scoped HR head: their people only), overdue first."""
    today = date.today()
    rows = (db.query(DisclosureAnswer).join(Employee, Employee.id == DisclosureAnswer.employee_id)
            .filter(DisclosureAnswer.round_id == r.id).all())
    people = []
    for a in rows:
        e = a.employee
        people.append({"answer_id": a.id, "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code,
                                                       "is_active": e.is_active},
                       "status": a.status, "due_on": a.due_on.isoformat(),
                       "overdue": a.status == "pending" and a.due_on < today, "submitted_at": _iso(a.submitted_at),
                       "late": bool(a.submitted_at and a.submitted_at.date() > a.due_on),
                       "reminders": a.reminders or 0, "reminded_at": _iso(a.reminded_at)})
    people.sort(key=lambda p: (not p["overdue"], p["status"] != "pending", p["employee"]["name"] or ""))
    c = _counts(db, [r.id], today)[r.id]
    return {**_round_head(r), **c, "people": people}


def answer_view(db: Session, hr: Employee, answer_id: int, request=None) -> dict:
    from app.services.audit_service import log_action
    a = db.query(DisclosureAnswer).filter(DisclosureAnswer.id == answer_id).first()
    if a is None or a.round is None or a.round.form_id not in {f.id for f in visible_forms(db)}:
        raise HTTPException(404, "Disclosure not found")
    e = a.employee
    log_action(db, "disclosure_answer_viewed", hr.id, {"answer_id": a.id, "employee_id": a.employee_id},
               request=request, resource_type="disclosure_answer", resource_id=a.id)
    return {"id": a.id, "round": _round_head(a.round), "employee": {"id": e.id, "name": e.name,
                                                                     "employee_code": e.employee_code},
            "status": a.status, "due_on": a.due_on.isoformat(), "submitted_at": _iso(a.submitted_at),
            "questions": _questions_for(a), "answers": a.answers or {}}


# ─────────────────────────────────────────────────────────────── the Inbox

def inbox_items(db: Session, user: Employee) -> list[dict]:
    """The person's disclosures to fill (kind "disclosure"); HR with access: rounds with people overdue."""
    from app.services.inbox import _day as day, _iso as iso
    today = date.today()
    out = []
    for a in (db.query(DisclosureAnswer).execution_options(skip_scope=True)
              .join(DisclosureForm, DisclosureForm.id == DisclosureAnswer.form_id)
              .filter(DisclosureAnswer.employee_id == user.id, DisclosureAnswer.status == "pending",
                      DisclosureForm.is_active == True).limit(20)):  # noqa: E712
        f = db.get(DisclosureForm, a.form_id)
        out.append({"kind": "disclosure", "id": f"disclosure-{a.id}", "title": f.title,
                    "subtitle": f"due {day(a.due_on)}", "employee": None, "created_at": iso(a.created_at),
                    "overdue": a.due_on < today, "link": "/disclosures", "actions": []})
    if user.role == "admin" and access(user):
        forms = {f.id: f for f in visible_forms(db) if f.is_active}
        late: dict[int, int] = {}
        for (rid,) in (db.query(DisclosureAnswer.round_id).join(Employee, Employee.id == DisclosureAnswer.employee_id)
                       .filter(DisclosureAnswer.status == "pending", DisclosureAnswer.due_on < today,
                               DisclosureAnswer.form_id.in_(list(forms) or [-1]), Employee.is_active == True)):  # noqa: E712
            late[rid] = late.get(rid, 0) + 1
        for rid, n in sorted(late.items()):
            r = db.get(DisclosureRound, rid)
            out.append({"kind": "disclosure_overdue", "id": rid, "title": f"Disclosures overdue: {r.title}",
                        "subtitle": f"{n} {'person' if n == 1 else 'people'} past the due date", "employee": None,
                        "created_at": iso(datetime.combine(r.opened_on, datetime.min.time())), "overdue": True,
                        "link": f"/disclosures/admin?round={rid}", "actions": []})
    return out


# ─────────────────────────────────────────────────────────────── retention

KEEP_YEARS = 7


def purge_old(db: Session, today: date | None = None, held: set | None = None) -> int:
    """Answers older than KEEP_YEARS (from when they were asked) are deleted, people on legal hold kept; rounds left
    with no answers go too (retention.run_daily)."""
    today = today or date.today()
    try:
        cut_day = today.replace(year=today.year - KEEP_YEARS)
    except ValueError:                                         # 29 Feb
        cut_day = today.replace(year=today.year - KEEP_YEARS, day=28)
    cut = datetime.combine(cut_day, datetime.min.time())
    rows = (db.query(DisclosureAnswer).execution_options(skip_scope=True)
            .filter(DisclosureAnswer.created_at < cut).all())
    rows = [a for a in rows if a.employee_id not in (held or set())]
    rids = {a.round_id for a in rows}
    for a in rows:
        db.delete(a)
    db.flush()
    for r in db.query(DisclosureRound).filter(DisclosureRound.id.in_(rids or [-1])):
        if not db.query(DisclosureAnswer.id).filter(DisclosureAnswer.round_id == r.id).first():
            db.delete(r)
    return len(rows)
