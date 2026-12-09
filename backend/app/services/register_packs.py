"""Roadmap 36 D: the format packs for contract labour registers and returns, as data.

A pack: label, rules (osh / clra), state, language, law, and per register its title, form, rule and columns
[(key, heading)]. "@days" in columns stands for one column per day of the month. Not checked against the Gazette:
every pack and every file says so.
"""
from __future__ import annotations

ADVISOR = "Confirm with an advisor: this format was not checked against the Gazette."

REGISTERS = ("contractors", "workers", "muster", "wages", "deductions", "fines", "advances", "overtime")
RETURNS = ("half_yearly", "annual")
SLIP_LANGS = ("en", "hi")

S, C, N = ("sl", "Sl. No."), ("contractor", "Contractor"), ("name", "Name of the Workman")
REL, WORK, REM = ("relative", "Father's / Husband's Name"), ("work", "Designation / Nature of Work"), ("remarks", "Remarks")

_CLRA = {
    "contractors": {"title": "Register of Contractors", "form": "Form XII", "rule": "Rule 74", "columns": [
        S, ("contractor", "Name and Address of the Contractor"), ("work", "Nature of Work on Contract"),
        ("location", "Location of Contract Work"), ("from", "Period of Contract: From"), ("to", "Period of Contract: To"),
        ("max_workers", "Maximum No. of Workmen Employed by the Contractor")]},
    "workers": {"title": "Register of Workmen Employed by Contractor", "form": "Form XIII", "rule": "Rule 75",
                "columns": [
        S, C, ("name", "Name and Surname of the Workman"), ("age_sex", "Age and Sex"), REL,
        ("work", "Nature of Employment / Designation"),
        ("permanent_address", "Permanent Home Address (Village, Tehsil / Taluk, District)"), ("local_address", "Local Address"),
        ("joined", "Date of Commencement of Employment"), ("sign", "Signature or Thumb Impression of the Workman"),
        ("left", "Date of Termination of Employment"), ("left_reason", "Reasons for Termination"), REM]},
    "muster": {"title": "Muster Roll", "form": "Form XVI", "rule": "Rule 78(1)(a)(i)", "columns": [
        S, C, N, REL, ("sex", "Sex"), ("@days", ""), ("present", "Days Present"), REM]},
    "wages": {"title": "Register of Wages", "form": "Form XVII", "rule": "Rule 78(1)(a)(i)", "columns": [
        S, C, N, ("reg_no", "Serial No. in the Register of Workmen"), ("work", "Designation / Nature of Work Done"),
        ("days", "No. of Days Worked"), ("units", "Units of Work Done"), ("rate", "Daily Rate of Wages / Piece Rate"),
        ("wages", "Basic Wages and Dearness Allowance"), ("ot_pay", "Overtime"), ("other", "Other Cash Payments"),
        ("gross", "Total"), ("deductions", "Deductions, if Any"), ("net", "Net Amount Paid"),
        ("sign", "Signature / Thumb Impression of the Workman"),
        ("initials", "Initials of the Contractor or His Representative")]},
    "deductions": {"title": "Register of Deductions for Damage or Loss", "form": "Form XX", "rule": "Rule 78(1)(a)(ii)",
                   "kinds": ["damage"], "columns": [
        S, C, N, REL, WORK, ("particulars", "Particulars of Damage or Loss"), ("happened", "Date of Damage or Loss"),
        ("cause", "Whether the Workman Showed Cause Against the Deduction"),
        ("witness", "Name of the Person in Whose Presence the Explanation Was Heard"),
        ("amount", "Amount of Deduction Imposed"), ("instalments", "No. of Instalments"),
        ("recovered", "Date of Recovery"), REM]},
    "fines": {"title": "Register of Fines", "form": "Form XXI", "rule": "Rule 78(1)(a)(ii)", "kinds": ["fine"],
              "columns": [
        S, C, N, REL, WORK, ("act", "Act / Omission for Which Fine Imposed"), ("happened", "Date of Offence"),
        ("cause", "Whether the Workman Showed Cause Against the Fine"),
        ("witness", "Name of the Person in Whose Presence the Explanation Was Heard"),
        ("wage_period", "Wage Period"), ("wages_payable", "Wages Payable"), ("amount", "Amount of Fine Imposed"),
        ("realised", "Date on Which Fine Realised"), REM]},
    "advances": {"title": "Register of Advances", "form": "Form XXII", "rule": "Rule 78(1)(a)(ii)", "kinds": ["advance"],
                 "columns": [
        S, C, N, REL, WORK, ("wage_period", "Wage Period"), ("wages_payable", "Wages Payable"),
        ("advance", "Date and Amount of Advance Given"), ("purpose", "Purpose(s) for Which Advance Made"),
        ("instalments", "No. of Instalments by Which Advance to Be Repaid"),
        ("repaid", "Date and Amount of Each Instalment Repaid"), ("last_repaid", "Date on Which Last Instalment Was Repaid"),
        REM]},
    "overtime": {"title": "Register of Overtime", "form": "Form XXIII", "rule": "Rule 78(1)(a)(iii)", "columns": [
        S, C, N, REL, ("sex", "Sex"), WORK, ("ot_dates", "Dates on Which Overtime Worked"),
        ("ot_hours", "Total Overtime Worked (Hours)"), ("normal_rate", "Normal Rate of Wages (per Hour)"),
        ("ot_rate", "Overtime Rate of Wages (per Hour)"), ("ot_pay", "Overtime Earnings"),
        ("paid_on", "Date on Which Overtime Wages Paid"), REM]},
    "slip": {"title": "Wage Slip", "form": "Form XIX", "rule": "Rule 78(1)(b)"},
    "half_yearly": {"title": "Half-Yearly Return of the Contractor", "form": "Form XXIV", "rule": "Rule 82(1)"},
    "annual": {"title": "Annual Return of the Principal Employer", "form": "Form XXV", "rule": "Rule 82(2)"},
}

_OSH = {
    "contractors": {"title": "Register of Contractors", "form": None, "rule": None, "columns": [
        S, ("contractor", "Name and Address of the Contractor"), ("licence", "Licence No. and Validity"),
        ("codes", "EPF / ESIC Codes"), ("order_no", "Work Order No."), ("work", "Nature of Work"),
        ("location", "Location of Work"), ("from", "Period of Contract: From"), ("to", "Period of Contract: To"),
        ("max_workers", "Maximum No. of Contract Workers"), ("workers", "Contract Workers in the Month")]},
    "workers": {"title": "Register of Contract Workers", "form": None, "rule": None, "columns": [
        S, C, ("code", "Employee Code"), ("name", "Name"), ("sex", "Gender"), ("dob", "Date of Birth"),
        ("relative", "Father's / Spouse's Name"), ("work", "Nature of Work / Designation"), ("grade", "Category (Skill)"),
        ("joined", "Date of Joining the Site"), ("uan", "UAN"), ("esic", "ESIC IP No."), ("aadhaar", "Aadhaar (Last 4)"),
        ("local_address", "Present Address"), ("permanent_address", "Permanent Address"),
        ("card_no", "Employment Card No."), ("left", "Date of Exit"), ("left_reason", "Reason for Exit"),
        ("sign", "Signature / Thumb Impression"), REM]},
    "muster": {"title": "Attendance Register (Muster Roll)", "form": None, "rule": None, "columns": [
        S, C, ("code", "Employee Code"), ("name", "Name"), ("sex", "Gender"), ("@days", ""),
        ("present", "Days Present"), ("leave", "Leave Days"), ("ot_hours", "Overtime Hours"), REM]},
    "wages": {"title": "Register of Wages-cum-Muster Roll", "form": None, "rule": None, "columns": [
        S, C, ("code", "Employee Code"), ("name", "Name"), ("work", "Nature of Work"), ("@days", ""),
        ("days", "Days Worked"), ("rate", "Rate of Wages"), ("wages", "Basic + DA + Allowances"),
        ("ot_hours", "Overtime Hours"), ("ot_pay", "Overtime Pay"), ("gross", "Gross Wages"),
        ("deductions", "Total Deductions"), ("net", "Net Wages Paid"), ("paid_on", "Date of Payment"),
        ("sign", "Signature / Thumb Impression")]},
    "deductions": {"title": "Register of Deductions", "form": None, "rule": None,
                   "kinds": ["damage", "canteen", "uniform", "other"], "columns": [
        S, C, ("code", "Employee Code"), ("name", "Name"), ("nature", "Nature of Deduction"),
        ("particulars", "Particulars"), ("wage_period", "Wage Period"), ("wages_payable", "Wages Payable"),
        ("amount", "Amount Deducted"), ("recovered", "Date of Recovery"), REM]},
    "fines": {"title": "Register of Fines", "form": None, "rule": None, "kinds": ["fine"], "columns": [
        S, C, ("code", "Employee Code"), ("name", "Name"), ("act", "Act / Omission for Which Fine Imposed"),
        ("wage_period", "Wage Period"), ("wages_payable", "Wages Payable"), ("amount", "Amount of Fine"),
        ("realised", "Date on Which Fine Realised"), REM]},
    "advances": {"title": "Register of Advances and Loans", "form": None, "rule": None, "kinds": ["advance", "loan"],
                 "columns": [
        S, C, ("code", "Employee Code"), ("name", "Name"), ("kind", "Advance / Loan"),
        ("advance", "Date and Amount Given"), ("purpose", "Purpose"), ("instalments", "No. of Instalments"),
        ("repaid", "Recovered This Month"), ("repaid_total", "Recovered to Date"), ("balance", "Balance"), REM]},
    "overtime": {"title": "Register of Overtime", "form": None, "rule": None, "columns": [
        S, C, ("code", "Employee Code"), ("name", "Name"), ("sex", "Gender"), ("ot_dates", "Dates of Overtime"),
        ("ot_hours", "Overtime Hours"), ("normal_rate", "Normal Rate (per Hour)"), ("ot_rate", "Overtime Rate (per Hour)"),
        ("ot_pay", "Overtime Pay"), ("paid_on", "Date of Payment"), REM]},
    "slip": {"title": "Wage Slip", "form": None, "rule": None},
    "half_yearly": {"title": "Half-Yearly Return of the Contractor", "form": None, "rule": None},
    "annual": {"title": "Annual Return of the Principal Employer (Contract Labour)", "form": None, "rule": None},
}

FILL = "Fill by hand"
HALF_YEARLY_ITEMS = [
    ("contractor", "Name and Address of the Contractor"), ("establishment", "Name and Address of the Establishment"),
    ("principal", "Name and Address of the Principal Employer"), ("licence", "Licence No. and Validity"),
    ("period", "Duration of the Contract"),
    ("days_pe", "Days the Principal Employer's Establishment Worked in the Half-Year"),
    ("days_contractor", "Days the Contractor's Establishment Worked in the Half-Year"),
    ("max_total", "Maximum Contract Labour Employed on Any Day"), ("max_men", "Men (Most on Any Day)"),
    ("max_women", "Women (Most on Any Day)"), ("max_other", "Others (Most on Any Day)"),
    ("hours", "Daily Hours of Work and Spread-Over"), ("weekly_off", "Weekly Holiday Observed On"),
    ("weekly_off_paid", "Whether the Weekly Holiday Was Paid"), ("ot_hours", "Man-Hours of Overtime Worked"),
    ("mandays", "Man-Days Worked"), ("wages", "Amount of Wages Paid"), ("deductions", "Amount of Deductions From Wages"),
    ("canteen", "Canteen Provided"), ("rest_rooms", "Rest Rooms Provided"), ("drinking_water", "Drinking Water Provided"),
    ("creche", "Creche Provided"), ("first_aid", "First Aid Provided")]
HALF_YEARLY_MONTHS = [("month", "Month"), ("source", "Wage Sheet"), ("workers", "Workers"), ("mandays", "Man-Days"),
                      ("gross", "Wages"), ("deductions", "Deductions"), ("net", "Net Paid")]
ANNUAL_ITEMS = [
    ("principal", "Name and Address of the Principal Employer"), ("establishment", "Name and Address of the Establishment"),
    ("registration", "Registration No."), ("manager", "Name of the Manager or Person Responsible for Supervision"),
    ("contractors", "Number of Contractors Who Worked in the Year"),
    ("days", "Number of Days Contract Labour Was Employed"), ("max_total", "Maximum Contract Labour Employed on Any Day"),
    ("mandays", "Total Man-Days Worked by Contract Labour")]
ANNUAL_CONTRACTORS = [S, ("contractor", "Name and Address of the Contractor"), ("licence", "Licence No."),
                      ("period", "Period of Contract"), ("max_total", "Maximum Contract Labour on Any Day"),
                      ("days", "Days Worked"), ("mandays", "Man-Days Worked")]

for _base in (_CLRA, _OSH):
    _base["half_yearly"].update(items=HALF_YEARLY_ITEMS, columns=HALF_YEARLY_MONTHS)
    _base["annual"].update(items=ANNUAL_ITEMS, columns=ANNUAL_CONTRACTORS)

CENTRAL_LAW = {
    "osh": "Occupational Safety, Health and Working Conditions Code, 2020 and the Central Rules, 2026",
    "clra": "Contract Labour (Regulation and Abolition) Act, 1970 and the Central Rules, 1971",
}

# state: (key prefix, OSH rules, CLRA rules, default slip language)
STATES = {
    "Maharashtra": ("mh", "Maharashtra Occupational Safety, Health and Working Conditions Rules",
                    "Maharashtra Contract Labour (Regulation and Abolition) Rules, 1971", "en"),
    "Gujarat": ("gj", "Gujarat Occupational Safety, Health and Working Conditions Rules",
                "Gujarat Contract Labour (Regulation and Abolition) Rules, 1972", "en"),
    "Haryana": ("hr", "Haryana Occupational Safety, Health and Working Conditions Rules",
                "Haryana Contract Labour (Regulation and Abolition) Rules", "hi"),
    "Tamil Nadu": ("tn", "Tamil Nadu Occupational Safety, Health and Working Conditions Rules",
                   "Tamil Nadu Contract Labour (Regulation and Abolition) Rules, 1975", "en"),
    "Karnataka": ("ka", "Karnataka Occupational Safety, Health and Working Conditions Rules",
                  "Karnataka Contract Labour (Regulation and Abolition) Rules, 1974", "en"),
}


def _copy(base: dict, state: bool) -> dict:
    out = {}
    for k, v in base.items():
        r = dict(v)
        if "columns" in r:
            r["columns"] = list(r["columns"])
        if state:
            r["rule"] = None                 # state rules number their own sections
        out[k] = r
    return out


def _build() -> dict:
    packs = {
        "central_osh": {"label": "Central OSH 2026", "rules": "osh", "state": None, "lang": "en",
                        "law": CENTRAL_LAW["osh"], "registers": _copy(_OSH, False)},
        "central_clra": {"label": "CLRA 1971 Central", "rules": "clra", "state": None, "lang": "en",
                         "law": CENTRAL_LAW["clra"], "registers": _copy(_CLRA, False)},
    }
    for state, (code, osh, clra, lang) in STATES.items():
        packs[f"{code}_osh"] = {"label": f"{state} OSH", "rules": "osh", "state": state, "lang": lang, "law": osh,
                                "registers": _copy(_OSH, True)}
        packs[f"{code}_clra"] = {"label": f"{state} CLRA", "rules": "clra", "state": state, "lang": lang, "law": clra,
                                 "registers": _copy(_CLRA, True)}
    for p in packs.values():
        p["advisor"] = ADVISOR
    return packs


PACKS = _build()


def default_key(rules: str, state: str | None) -> str:
    code = STATES.get(state or "", (None,))[0]
    key = f"{code}_{rules}" if code else f"central_{rules}"
    return key if key in PACKS else "central_osh"


def reference(pack: dict, part: str) -> str:
    """"Form XVII · Rule 78(1)(a)(i) · <law>", as far as the pack knows it."""
    r = pack["registers"][part]
    return " · ".join(x for x in (r.get("form"), r.get("rule"), pack["law"]) if x)


def columns(pack: dict, part: str, days: int) -> list[tuple[str, str]]:
    out = []
    for key, head in pack["registers"][part]["columns"]:
        if key == "@days":
            out.extend((f"d{d}", str(d)) for d in range(1, days + 1))
        else:
            out.append((key, head))
    return out


def summary(key: str) -> dict:
    p = PACKS[key]
    return {"key": key, "label": p["label"], "rules": p["rules"], "state": p["state"], "lang": p["lang"],
            "law": p["law"], "advisor": p["advisor"],
            "registers": [{"key": k, "title": p["registers"][k]["title"], "form": p["registers"][k].get("form")}
                          for k in REGISTERS],
            "returns": [{"key": k, "title": p["registers"][k]["title"], "form": p["registers"][k].get("form")}
                        for k in RETURNS],
            "slip": {"title": p["registers"]["slip"]["title"], "form": p["registers"]["slip"].get("form")}}
