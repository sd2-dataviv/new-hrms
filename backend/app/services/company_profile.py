"""Roadmap 53: the company profile the system root fills in (the setup checklist), and what it switches off.

  QUESTIONS / PRESETS        the checklist and its starting answers per kind of company
  clean(profile, country)    the known answers only, the preset's for the rest
  derive(profile, country)   the modules a profile switches off (company_kind.MODULES keys)
  apply(e, profile, on, off) saved in legal_entities.rules: profile, kind, modules_off, setup_done
  preview(...)               the pages each role would see, nothing saved
  catalog()                  everything the System Console's checklist needs

The root decides what a company HAS; HR keeps the values inside it. Nothing is deleted when a module goes off.
"""
from __future__ import annotations

from datetime import datetime

from app.core.langs import LANGS, NAMES as LANG_NAMES
from app.services import company_kind
from app.services.india_compliance import STATE_CODES

# one code per state, by name (the table also has older codes of the same state)
STATES = sorted({n: c for c, n in reversed(list(STATE_CODES.items()))}.items())

SIZES = ("xs", "s", "m", "l")
WORKFORCE = ("permanent", "contract", "interns", "daily", "field", "remote")
ATTENDANCE = ("cctv", "biometric", "mobile", "kiosk", "web")
PEOPLE = ("hiring", "journeys", "probation", "learning", "surveys", "helpdesk", "assets", "gate", "esign", "cases",
          "feed", "benefits", "cctv")
SIGNIN = ("password", "otp", "sso")


def _q(key, label, help_, type_, options):
    return {"key": key, "label": label, "help": help_, "type": type_,
            "options": [{"value": v, "label": lab, "help": h} for v, lab, h in options]}


QUESTIONS = [
    _q("kind", "Kind of Work", "Decides which work pages the company starts with.", "one",
       [(k, label, text) for k, (label, text) in company_kind.KINDS.items()]),
    _q("size", "How Many People", "Small companies get a simpler menu.", "one",
       [("xs", "1 to 10", "Owner approves; no departments needed"), ("s", "11 to 50", ""),
        ("m", "51 to 200", ""), ("l", "More than 200", "")]),
    _q("sites", "Offices or Sites", "One place hides the site and transfer settings.", "one",
       [("one", "One Office Only", ""), ("many", "Several Sites", "Factories, branches, shops or project sites")]),
    _q("states", "States in India", "Sets professional tax, LWF, minimum wage and state holidays.", "many",
       [(c, n, "") for n, c in STATES]),
    _q("workforce", "Who Works Here", "Each kind of worker brings its own pages.", "many",
       [("permanent", "Permanent Staff", ""), ("contract", "Contract Labour", "Through agencies (CLRA)"),
        ("interns", "Interns and Apprentices", ""), ("daily", "Daily Wage or Piece Rate", ""),
        ("field", "Field Staff", "Sales and service on the road, with GPS"), ("remote", "Work From Home", "")]),
    _q("attendance", "How Attendance Is Taken", "Only these ways show in the menu and settings.", "many",
       [("cctv", "CCTV and Face", "IP cameras at the gate"), ("biometric", "Biometric Machine", ""),
        ("mobile", "Mobile App", "With GPS and selfie"), ("kiosk", "Kiosk", "A shared tablet at the gate"),
        ("web", "Web Punch", "From the browser")]),
    _q("shifts", "Shifts", "", "one",
       [("none", "No Shifts", "One working time for all"), ("fixed", "Fixed Shifts", ""),
        ("rotational", "Rotating Shifts", "")]),
    _q("overtime", "Overtime", "Paid overtime with approval.", "bool", []),
    _q("pay", "Payroll", "How pay is worked out; 'Outside' hides payroll and keeps the export.", "one",
       [("fixed", "Fixed Monthly Salary", ""), ("attendance", "By Attendance", "Paid days from attendance"),
        ("daily", "Daily Wage", ""), ("piece", "Piece Rate", ""), ("none", "Payroll Outside This App", "")]),
    _q("expenses", "Expense Claims", "Travel and other claims with approval.", "bool", []),
    _q("people", "People Features", "Switch on only what the company uses.", "many",
       [("hiring", "Hiring", "Vacancies, applicants, careers page"), ("journeys", "Onboarding Journeys", ""),
        ("probation", "Probation", ""), ("learning", "Learning", "Courses and training"),
        ("surveys", "Surveys", ""), ("helpdesk", "Helpdesk", "Questions to HR"), ("assets", "Assets", ""),
        ("gate", "Gate and Visitors", ""), ("esign", "Agreements and E-sign", ""),
        ("cases", "Employee Relations", "Disciplinary cases"), ("feed", "Company Feed", ""),
        ("benefits", "Benefits", "Insurance and other plans"),
        ("supplies", "Supplies", "Stationery and pantry stock, requests, reorders and purchase orders"),
        ("cctv", "CCTV Alerts", "AI alerts for cash and vault areas, for security staff")]),
    _q("performance", "Performance", "", "one",
       [("none", "Not Now", ""), ("review", "Yearly Review", ""), ("okr", "Goals, OKRs and 1:1s", "")]),
    _q("approvals", "Approvals", "Who approves leave and requests.", "one",
       [("none", "The Owner", "No approval steps"), ("one", "The Manager", ""), ("two", "Manager, Then HR", "")]),
    _q("languages", "Languages", "Offered in the language menu; English always stays.", "many",
       [(c, LANG_NAMES[c], "") for c in LANGS]),
    _q("language", "Language for New People", "", "one", [(c, LANG_NAMES[c], "") for c in LANGS]),
    _q("signin", "Sign-in Ways", "", "many",
       [("password", "Password", ""), ("otp", "Code by SMS or WhatsApp", "For workers without email"),
        ("sso", "Google or Microsoft", "")]),
    _q("ai", "AI Assistant", "", "one",
       [("off", "Off", ""), ("hr", "HR Only", ""), ("everyone", "Everyone", "Each within their own access")]),
]
KEYS = [q["key"] for q in QUESTIONS]
_ONE = {q["key"]: {o["value"] for o in q["options"]} for q in QUESTIONS if q["type"] in ("one", "many")}

_BASE = {"kind": "all", "size": "m", "sites": "many", "states": [], "workforce": ["permanent"],
         "attendance": ["mobile", "web"], "shifts": "fixed", "overtime": True, "pay": "fixed", "expenses": True,
         "people": [x for x in PEOPLE if x not in company_kind.OPT_IN], "performance": "review", "approvals": "one", "languages": list(LANGS),
         "language": "en", "signin": ["password", "otp"], "ai": "everyone"}

PRESETS = {
    "small_office": ("Small Office", "1 to 10 people in one office; the owner approves",
                     {"kind": "office", "size": "xs", "sites": "one", "attendance": ["mobile", "web"],
                      "shifts": "none", "overtime": False, "people": ["esign", "assets"], "performance": "none",
                      "approvals": "none", "languages": ["en", "hi"], "ai": "everyone"}),
    "office_firm": ("Office or Firm", "CA, law, consultancy or trading; one or more offices",
                    {"kind": "firm", "size": "s", "sites": "one", "attendance": ["mobile", "web"], "shifts": "none",
                     "overtime": False, "people": ["hiring", "probation", "esign", "assets", "helpdesk"],
                     "performance": "review", "languages": ["en", "hi"]}),
    "it": ("IT or Startup", "Projects, timesheets, goals and work from home",
           {"kind": "it", "size": "s", "sites": "one", "workforce": ["permanent", "interns", "remote"],
            "attendance": ["web", "mobile"], "shifts": "none", "overtime": False,
            "people": ["hiring", "journeys", "probation", "learning", "surveys", "helpdesk", "assets", "esign", "feed",
                       "benefits"], "performance": "okr", "languages": ["en", "hi"], "signin": ["password", "sso"]}),
    "factory_in": ("Factory in India", "Plant with shifts, CCTV attendance, contract labour and the gate",
                   {"kind": "factory", "size": "m", "sites": "many", "workforce": ["permanent", "contract", "daily"],
                    "attendance": ["cctv", "biometric", "kiosk"], "shifts": "rotational", "overtime": True,
                    "pay": "attendance", "people": ["hiring", "probation", "gate", "assets", "cases", "helpdesk"],
                    "performance": "review", "approvals": "two", "languages": ["en", "hi", "mr"], "language": "hi",
                    "signin": ["password", "otp"]}),
    "gulf": ("Gulf Company", "UAE, Saudi Arabia or another Gulf country: WPS, gratuity, visas, Arabic",
             {"kind": "office", "size": "m", "sites": "many", "workforce": ["permanent", "contract"],
              "attendance": ["cctv", "mobile"], "shifts": "fixed", "pay": "fixed",
              "people": ["hiring", "probation", "assets", "esign", "helpdesk", "benefits"],
              "languages": ["en", "ar", "ur", "hi", "ml"], "language": "en"}),
    "retail": ("Retail or Shops", "Many small outlets, mobile punch, daily staff",
               {"kind": "retail", "size": "m", "sites": "many", "workforce": ["permanent", "daily"],
                "attendance": ["mobile", "kiosk"], "shifts": "rotational", "pay": "attendance",
                "people": ["hiring", "probation", "assets", "helpdesk"], "performance": "none",
                "languages": ["en", "hi"], "signin": ["password", "otp"]}),
    "construction": ("Construction or Project Sites", "Sites, field crews, GPS and contract labour",
                     {"kind": "construction", "size": "m", "sites": "many",
                      "workforce": ["permanent", "contract", "daily", "field"],
                      "attendance": ["mobile", "biometric"], "shifts": "fixed", "pay": "attendance",
                      "people": ["hiring", "gate", "assets", "cases"], "performance": "none",
                      "languages": ["en", "hi"], "language": "hi", "signin": ["password", "otp"]}),
    "all": ("All Features", "Everything switched on, as before",
            {"workforce": list(WORKFORCE), "attendance": list(ATTENDANCE), "shifts": "rotational",
             "performance": "okr"}),
}


def preset_profile(key: str) -> dict:
    return {**_BASE, **PRESETS.get(key, PRESETS["all"])[2], "preset": key if key in PRESETS else "all"}


def clean(profile: dict | None, country: str = "IN") -> dict:
    """Known answers only; the preset's (or All Features') for the rest; states only for India."""
    given = profile if isinstance(profile, dict) else {}
    out = preset_profile(given.get("preset") or "all")
    for k in KEYS:
        if k not in given:
            continue
        v = given[k]
        q = next(q for q in QUESTIONS if q["key"] == k)
        if q["type"] == "bool":
            out[k] = bool(v)
        elif q["type"] == "one" and v in _ONE[k]:
            out[k] = v
        elif q["type"] == "many" and isinstance(v, list):
            out[k] = [x for x in dict.fromkeys(v) if x in _ONE[k]]
    if "en" not in out["languages"]:
        out["languages"] = ["en", *out["languages"]]
    if out["language"] not in out["languages"]:
        out["language"] = "en"
    if (country or "IN").upper() != "IN":
        out["states"] = []
    return out


def derive(profile: dict, country: str = "IN") -> list[str]:
    """The modules this profile switches off."""
    p = clean(profile, country)
    kind, work, people, small = p["kind"], set(p["workforce"]), set(p["people"]), p["size"] == "xs"
    on = {
        "factory": kind in ("factory", "all"),
        "cameras": "cctv" in p["attendance"] or kind == "all",
        "contract": "contract" in work,
        "manpower": kind in ("factory", "construction", "retail", "all") and not small,
        "gate": "gate" in people,
        "field": "field" in work,
        "timesheets": kind in ("it", "firm", "construction", "all"),
        "goals": p["performance"] == "okr",
        "interns": "interns" in work,
        "hiring": "hiring" in people,
        "learning": "learning" in people,
        "ai": p["ai"] != "off",
        "payroll": p["pay"] != "none",
        "expenses": bool(p["expenses"]),
        "performance": p["performance"] != "none",
        "surveys": "surveys" in people,
        "helpdesk": "helpdesk" in people,
        "assets": "assets" in people,
        "relations": "cases" in people,
        "shifts": p["shifts"] != "none",
        "feed": "feed" in people,
        "journeys": "journeys" in people,
        "probation": "probation" in people,
        "benefits": "benefits" in people,
        "tax_in": (country or "IN").upper() == "IN" and p["pay"] != "none",
        "insights": not small,
        "esign": "esign" in people,
        "orgchart": not small,
    }
    return [m for m in company_kind.MODULES if not on.get(m, True)]


def _kind(profile: dict) -> str:
    k = profile.get("kind")
    return k if k in company_kind.KINDS else "all"


def final_off(profile: dict, country: str, on=(), off=()) -> list[str]:
    """The profile's modules off, less the root's own `on`, plus its own `off`."""
    keep = set(company_kind.MODULES)
    out = (set(derive(profile, country)) - set(on or ())) | (set(off or ()) & keep)
    return company_kind.ordered(out)


def opt_in_on(profile: dict, on=(), off=()) -> list[str]:
    """68: the opt-in modules (company_kind.OPT_IN) this profile or the root's own `on` switches on."""
    chosen = set((profile or {}).get("people") or ()) | set(on or ())
    return [m for m in company_kind.OPT_IN if m in chosen and m not in set(off or ())]


def view(e) -> dict:
    rules = (e.rules or {}) if e is not None else {}
    prof = rules.get("profile")
    return {"profile": prof if isinstance(prof, dict) else None, "setup_done": rules.get("setup_done"),
            "modules_off": company_kind.off_of(e), "on": list(rules.get("profile_on") or []),
            "off": list(rules.get("profile_off") or []), "kind": company_kind.kind_of(e)}


PAY_MODE = {"fixed": "fixed", "attendance": "attendance", "daily": "attendance", "piece": "attendance"}


def apply(e, profile: dict, on=(), off=()) -> dict:
    """Save the profile in the company's rules; returns {before, after} for the audit."""
    before = view(e)
    p = clean(profile, e.country)
    keep = set(company_kind.MODULES)
    on_ = company_kind.ordered(set(on or ()) & keep)
    off_ = company_kind.ordered(set(off or ()) & keep)
    rules = dict(e.rules or {})
    old_pay = (rules.get("profile") or {}).get("pay") if isinstance(rules.get("profile"), dict) else None
    if p.get("pay") in PAY_MODE and p["pay"] != old_pay:     # a new pay answer sets the salary mode once
        rules["pay_mode"] = PAY_MODE[p["pay"]]
    rules.update(profile=p, kind=_kind(p), modules_off=final_off(p, e.country, on_, off_), profile_on=on_,
                 modules_on=opt_in_on(p, on_, off_), profile_off=off_, setup_done=datetime.utcnow().replace(microsecond=0).isoformat())
    e.rules = rules
    company_kind.forget()
    return {"before": before, "after": view(e)}


# ─────────────────────────────────────────────────────────────── the preview

ROLES = {"hr": "admin", "manager": "manager", "employee": "employee"}


def _perms(role: str) -> set[str]:
    """A plain person of the role (HR: Full HR)."""
    from app.core.permissions import GATE_DESK, permissions_for
    return set(permissions_for(role)) | ({GATE_DESK} if role == "admin" else set())


def preview(profile: dict, country: str, on=(), off=()) -> dict:
    from app.services import app_map
    chosen = opt_in_on(profile, on, off)
    modules_off = company_kind.ordered(set(final_off(profile, country, on, off))
                                       | {m for m in company_kind.OPT_IN if m not in chosen})
    plan = {"cloud": False, "company_off": modules_off}
    names = {p["path"]: p["label"] for p in app_map._data()["menu"]["pages"]}
    groups = {**dict(app_map._data()["menu"]["groups"]["me"]), **dict(app_map._data()["menu"]["groups"]["manage"])}
    pages, menus = {}, {}
    for who, role in ROLES.items():
        m = app_map._menu(_perms(role), plan, {"ai": "ai" not in modules_off, "cases": False})
        space = m["manage"] if who != "employee" and m["manage"] else m["me"]
        paths = {p for _, ps in m["me"] + m["manage"] for p in ps}
        pages[who] = len(paths)
        menus[who] = [[groups.get(g, g), [names.get(p, p) for p in ps]] for g, ps in space]
    return {"modules_off": modules_off, "pages": pages, "menu": menus,
            "hidden": [{"key": k, "label": company_kind.MODULES[k][0]} for k in modules_off]}


def catalog() -> dict:
    return {"presets": [{"key": k, "label": lab, "description": text, "profile": preset_profile(k)}
                        for k, (lab, text, _) in PRESETS.items()],
            "questions": QUESTIONS,
            "modules": [{"key": m, "label": label} for m, (label, _) in company_kind.MODULES.items()],
            "states": [{"code": c, "name": n} for n, c in STATES],
            "languages": [{"code": c, "name": LANG_NAMES[c]} for c in LANGS]}


def languages_of(e) -> list[str] | None:
    """The languages a company offers, or None (all) when its setup has none."""
    prof = ((e.rules or {}) if e is not None else {}).get("profile")
    langs = prof.get("languages") if isinstance(prof, dict) else None
    out = [c for c in LANGS if c in langs] if isinstance(langs, list) else []
    return out if out and len(out) < len(LANGS) else None


def language_for_new(e) -> str | None:
    """A new person's language from the company setup; None keeps the browser's choice."""
    prof = ((e.rules or {}) if e is not None else {}).get("profile")
    code = prof.get("language") if isinstance(prof, dict) else None
    return code if code in LANGS and code != "en" else None


def answer_of(e, key: str):
    """One answer of the company's setup; None when it was never set up."""
    prof = ((e.rules or {}) if e is not None else {}).get("profile")
    return prof.get(key) if isinstance(prof, dict) else None


def answer_for(db, emp, key: str):
    """The answer of the person's own company."""
    from app.services import org_scope
    return answer_of(org_scope.entity_of(db, emp), key) if emp is not None else None


def signin_refuses(db, emp, way: str) -> bool:
    """True when the person's company set up its sign-in ways without this one; HR (admin) keeps every way."""
    if emp is None or emp.role == "admin":
        return False
    ways = answer_for(db, emp, "signin")
    if not isinstance(ways, list) or not ways or way in ways:
        return False
    return any(way_works(db, w) for w in ways)       # never lock people out when the chosen ways are not set up


def way_works(db, way: str) -> bool:
    if way == "password":
        return True
    if way == "otp":
        from app.services import login_codes
        return login_codes.login_enabled(db)
    if way == "sso":
        from app.models.sso import SsoProvider
        return db.query(SsoProvider).filter(SsoProvider.is_active == True).first() is not None  # noqa: E712
    return False
