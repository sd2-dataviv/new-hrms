"""
Stage 1: the organisation and the people of the fictional "Shreeji Auto Components" (India + UAE) on a test stack,
through the HTTP API only. Safe to re-run: everything is looked up by name / code before it is made.

Run from backend/ (module form only):
    .venv/Scripts/python -m scripts.demo_company.stage1_org_people            # setup + prepare and check the import files
    .venv/Scripts/python -m scripts.demo_company.stage1_org_people --import   # also run the imports and what follows them

Without --import: entities, divisions, sites, departments, shifts, pay grades, agency, the 4 demo logins, holidays,
devices, messaging check, and the import sheets in FILES_DIR/import (01_employees ... 06_assets, 00_with_errors),
each checked with POST /imports/{kind}/check (nothing imported). The opening-data sheets can only fully pass their
check after the employees exist (their rows name employee codes).
With --import: the imports (employees first), the login sheet, DOB / gender, HR roles (payroll officer, UAE HR),
the common password for the representatives, department heads, the HR Head's own salary structure, read-backs.
With --after-browser (the sheets were uploaded in the browser): the same follow-up steps without any import; a
representative who can't sign in with the common password yet gets it through an HR reset + change-password.
"""
from __future__ import annotations

import io
import json
import math
import random
import sys
from datetime import date

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from . import stage1_data as D
from .common import (ADMIN, API, PASSWORD, ApiError, folder, items, load_state, record, req, save_state, try_req,
                     update_state, upload, bug, login)

STAGE = "stage1"
IMPORT_DIR = folder("import")
FILES = {"employees": "01_employees.xlsx", "leave_balances": "02_leave_balances.xlsx", "loans": "03_loans.xlsx",
         "ytd": "04_ytd.xlsx", "allowances": "05_allowances.xlsx", "assets": "06_assets.xlsx"}
state = load_state()


def save(**kv):
    state.update(kv)
    save_state(state)


def safe(feature):
    """Run a step; a failure is recorded and the stage goes on."""
    def wrap(fn):
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except ApiError as e:
                record(STAGE, feature, False, f"API error: {e}")
            except Exception as e:  # noqa: BLE001
                record(STAGE, feature, False, f"{type(e).__name__}: {e}")
        return run
    return wrap


# ─────────────────────────────────────────── organisation

@safe("messaging provider stays test")
def messaging():
    s = req("GET", "/messaging/settings")
    if s.get("provider") != "test":
        req("PUT", "/messaging/settings", json={"provider": "test"})
        s = req("GET", "/messaging/settings")
    record(STAGE, "messaging provider stays test", s.get("provider") == "test", f"provider = {s.get('provider')}")


@safe("General shift (09:00-18:00)")
def general_shift():
    shifts = req("GET", "/shifts")
    g = next((s for s in shifts if s["name"] == "General"), None) or next(s for s in shifts if s["is_default"])
    s = req("PUT", f"/shifts/{g['id']}", json={"name": "General", **D.GENERAL})
    save(shifts={**state.get("shifts", {}), "General": g["id"]})
    record(STAGE, "General shift (09:00-18:00)", s["start"] == "09:00" and s["end"] == "18:00",
           f"id {g['id']}: {s['start']}-{s['end']}, grace {s['grace_minutes']} min, OT x{s['overtime_multiplier']}")


@safe("entities")
def entities():
    ents = req("GET", "/org/entities")
    india = next(e for e in ents if e["is_default"])
    body = {k: D.INDIA[k] for k in ("name", "legal_name", "address", "registration", "rules")}
    india = req("PUT", f"/org/entities/{india['id']}", json=body)
    uae = next((e for e in ents if e["name"] == D.UAE["name"]), None)
    if uae is None:
        uae = req("POST", "/org/entities", json=D.UAE)
    else:
        uae = req("PUT", f"/org/entities/{uae['id']}",
                  json={k: D.UAE[k] for k in ("legal_name", "address", "registration", "rules")})
    save(entities={"india": india["id"], "uae": uae["id"]})
    ok = india["legal_name"] == D.INDIA["legal_name"] and uae["currency"] == "AED" and india["factory"]
    record(STAGE, "entities", ok,
           f"India id {india['id']} '{india['name']}' ({india['legal_name']}, factory rules {india['factory']}, "
           f"reg {', '.join(india['registration'])}); UAE id {uae['id']} '{uae['name']}' ({uae['legal_name']}, "
           f"{uae['currency']}, {uae['timezone']}, weekend {uae['weekend_days']}, "
           f"WPS employer id {uae['rules'].get('wps_employer_id')})")
    divisions()


@safe("divisions")
def divisions():
    ents = {e["id"]: e for e in req("GET", "/org/entities")}
    out = {}
    for key, rows in D.DIVISIONS.items():
        eid = state["entities"][key]
        have = {d["name"]: d["id"] for d in ents[eid]["divisions"]}
        for name, code in rows:
            if name not in have:
                have[name] = req("POST", f"/org/entities/{eid}/divisions", json={"name": name, "code": code})["id"]
            out[name] = have[name]
    save(divisions=out)
    record(STAGE, "divisions", len(out) == 3, json.dumps(out))


@safe("sites")
def sites():
    locs = req("GET", "/locations")
    out = {}
    for key, name, ent, tz, st, lat, lng, radius, mode in D.SITES:
        body = {"name": name, "timezone": tz, "entity_id": state["entities"][ent], "state": st, "latitude": lat,
                "longitude": lng, "radius_m": radius, "geofence_mode": mode, "geofence_applies_to": "both"}
        cur = next((l for l in locs if l["name"] == name), None)
        if cur is None and key == "pune":
            cur = next((l for l in locs if l["id"] == 1), None)
        loc = req("PUT", f"/locations/{cur['id']}", json=body) if cur else req("POST", "/locations", json=body)
        out[key] = loc["id"]
    save(sites=out)
    locs = req("GET", "/locations")
    record(STAGE, "sites", len(out) == 3,
           "; ".join(f"{l['id']} {l['name']} ({l['entity']}, {l['state'] or '-'}, {l['timezone']}, geofence "
                     f"{l['geofence_mode']} {l['radius_m']} m @ {l['latitude']},{l['longitude']})" for l in locs))


@safe("departments")
def departments():
    deps = req("GET", "/departments")["departments"]
    by = {d["name"]: d for d in deps}
    if "HR & Admin" not in by and "HR" in by:
        by["HR & Admin"] = req("PUT", f"/departments/{by['HR']['id']}", json={"name": "HR & Admin", "code": "HRA"})
    out = {}
    for name, code in D.DEPARTMENTS:
        d = by.get(name)
        if d is None:
            d = req("POST", "/departments", json={"name": name, "code": code})
        elif d.get("code") != code:
            d = req("PUT", f"/departments/{d['id']}", json={"code": code})
        out[name] = d["id"]
    save(departments=out)
    record(STAGE, "departments", len(out) == len(D.DEPARTMENTS), ", ".join(out))


@safe("shifts")
def shifts():
    have = {s["name"]: s for s in req("GET", "/shifts")}
    out = dict(state.get("shifts", {}))
    # India's own default first: a new entity shift becomes the entity's default when it has none (see bugs)
    gi = have.get(D.GENERAL_INDIA) or req("POST", "/shifts", json={
        "name": D.GENERAL_INDIA, **D.GENERAL, "entity_id": state["entities"]["india"], "is_default": True})
    if not gi["is_default"]:
        gi = req("PUT", f"/shifts/{gi['id']}", json={"is_default": True})
    out[D.GENERAL_INDIA] = gi["id"]
    a = have.get("A shift")
    if a is not None and a["is_default"] and a["entity_id"] == state["entities"]["india"]:
        bug(STAGE, "A new entity shift silently becomes that entity's default shift",
            {"POST": "/api/shifts", "json": {"name": "A shift", "start_time": "06:00", "end_time": "14:00",
                                             "entity_id": state["entities"]["india"], "is_default": False}},
            {"status": 201, "is_default": True, "note": "GET /api/shifts then listed 'A shift' as default for "
             "entity 1, so every India employee without a roster entry moved from General 09:00-18:00 to "
             "06:00-14:00; only the company-wide General (entity null) existed before"},
            "With is_default false (or omitted) and a company-wide default shift in place, the new shift should "
            "not become the entity's default (or the API/UI should say so). Worked around by adding "
            "'General (Shreeji India)' as India's default.")
    for s in D.SHIFTS:
        body = {**D.SHIFT_COMMON, **s, "entity_id": state["entities"]["india"]}
        cur = have.get(s["name"])
        out[s["name"]] = (req("PUT", f"/shifts/{cur['id']}", json={k: v for k, v in body.items() if k != "entity_id"})
                          if cur else req("POST", "/shifts", json=body))["id"]
    uae_default = next((s for s in req("GET", "/shifts")
                        if s["is_default"] and s["entity_id"] == state["entities"]["uae"]), None)
    if uae_default:
        out["uae_default"] = uae_default["id"]
    save(shifts=out)
    all_ = req("GET", "/shifts")
    record(STAGE, "shifts", len(out) >= 4,
           "; ".join(f"{s['id']} {s['name']} {s['start']}-{s['end']}{' night' if s['is_night'] else ''}"
                     f"{' default' if s['is_default'] else ''} (entity {s['entity_id']}, offs {s['weekly_offs']})"
                     for s in all_))


@safe("pay grades and salary structures")
def grades():
    have = {g["name"]: g for g in items(req("GET", "/pay-grades"))}
    out = {}
    for name, ent, cur, lo, mid, hi in D.GRADES:
        g = have.get(name) or req("POST", "/pay-grades", json={"name": name, "entity_id": state["entities"][ent],
                                                               "currency": cur, "min_pay": lo, "mid_pay": mid,
                                                               "max_pay": hi})
        out[name] = g["id"]
    structs = {s["name"]: s["id"] for s in req("GET", "/salary/structures")}
    save(pay_grades=out, structures=structs)
    record(STAGE, "pay grades and salary structures", len(out) == len(D.GRADES) and D.STAFF in structs and D.FACTORY in structs,
           f"{len(out)} grades (W1-W3, S1-S3, M1-M2 INR; G1-G3 AED); structures in use: {structs}. "
           "Grades are set on people only through a job change (grade_change), not on create / import.")


@safe("contractor agency")
def agency():
    have = {a["name"]: a for a in req("GET", "/agencies")}
    a = have.get(D.AGENCY["name"]) or req("POST", "/agencies", json={**D.AGENCY, "default_shift_id": state["shifts"].get("A shift")})
    save(agency={"id": a["id"], "name": a["name"]})
    record(STAGE, "contractor agency", True, f"id {a['id']} {a['name']} (GSTIN {D.AGENCY['gstin']})")


# ─────────────────────────────────────────── the 4 demo logins

def employees_by_email():
    return {e["email"].lower(): e for e in req("GET", "/employees", params={"include_inactive": "true"})}


@safe("demo logins placed in the company")
def demo_logins():
    emps = employees_by_email()
    ids, notes = {}, []
    for email, d in D.DEMO.items():
        e = emps[email]
        body = {"employee_code": d["code"], "designation": d["designation"], "department": d["department"],
                "location_id": state["sites"][d["site"]], "division_id": state["divisions"][d["division"]],
                "phone": d["phone"], "join_date": d["join"], "date_of_birth": d["dob"], "gender": d["gender"],
                "nationality": "IN", "device_user_id": d["device"], "language": "en", "employment_type": "full_time"}
        if d.get("mgr"):
            body["reporting_manager_id"] = emps[d["mgr"]]["id"]
        e = req("PUT", f"/employees/{e['id']}", json=body)
        ids[email] = e["id"]
        if email != ADMIN[0]:                          # HR's own bank details: another pay HR person (after_import)
            demo_statutory(e, d)
        notes.append(f"{e['name']} ({email}) -> {d['code']} {d['designation']}, {d['department']}, site {e['location_id']}")
    save(demo_ids=ids)
    # Design is empty now that Bob is in Engineering
    deps = req("GET", "/departments")["departments"]
    design = next((x for x in deps if x["name"] == "Design" and x["is_active"]), None)
    if design and design["headcount"] == 0:
        try_req("PUT", f"/departments/{design['id']}", json={"is_active": False})
    record(STAGE, "demo logins placed in the company", len(ids) == 4, "; ".join(notes) +
           ". Carol's own manager (P1001, Plant Head) is set by the employee import (an update row).")
    demo_structures(ids)


def demo_statutory(e, d, as_=None):
    stat = {"uan": "10" + D.digits(10), "pan": D.pan(e["name"]), "bank_name": "HDFC Bank",
            "bank_account": D.digits(14), "bank_ifsc": "HDFC0" + D.digits(6), "payment_mode": "bank",
            "pf_number": ("PUPUN0987654000" if d["site"] == "pune" else "APHYD0456123000") + d["code"][1:]}
    ok, cur = try_req("GET", f"/compliance/employees/{e['id']}/statutory", as_=as_)
    if not (ok and cur.get("uan")):
        req("PUT", f"/compliance/employees/{e['id']}/statutory", json=stat, as_=as_)


@safe("demo logins' salary structures")
def demo_structures(ids):
    sid = state["structures"][D.STAFF]
    notes = []
    for email, eid in ids.items():
        if email == ADMIN[0]:
            notes.append("Admin: needs another HR person (after the import: the payroll officer sets it)")
            continue
        view = req("GET", f"/salary/employees/{eid}")
        if (view.get("structure") or {}).get("id") == sid or view.get("structure_id") == sid:
            notes.append(f"{email}: already on it")
            continue
        req("PUT", f"/salary/employees/{eid}/structure",
            json={"structure_id": sid, "from_month": "2026-04", "ctc_annual": D.DEMO[email]["ctc"], "note": "Demo set-up"})
        e = req("GET", f"/employees/{eid}")
        notes.append(f"{email}: CTC {D.DEMO[email]['ctc']:,} -> monthly {e['monthly_salary']}")
    record(STAGE, "demo logins' salary structures", True, "; ".join(notes))


# ─────────────────────────────────────────── holidays and devices

@safe("holidays 2026")
def holidays():
    have = {(h["date"], h["location_id"]) for h in req("GET", "/holidays", params={"year": 2026})}
    made = 0
    for key, rows in D.HOLIDAYS.items():
        loc = state["sites"][key]
        for day, name in rows:
            if (day, loc) not in have:
                req("POST", "/holidays", json={"date": day, "name": name, "location_id": loc})
                made += 1
    total = req("GET", "/holidays", params={"year": 2026})
    counts = {k: sum(1 for h in total if h["location_id"] == state["sites"][k]) for k in D.HOLIDAYS}
    record(STAGE, "holidays 2026", all(counts[k] == len(D.HOLIDAYS[k]) for k in counts),
           f"{made} added now; per site {counts}")


@safe("devices")
def devices():
    dev = dict(state.get("devices", {}))
    pune, hyd, dubai = (state["sites"][k] for k in ("pune", "hyd", "dubai"))
    # a face-model server of its own for the Pune cameras (its webhook secret is shown once)
    servers = req("GET", "/devices/servers")
    srv = next((s for s in servers if s.get("name") == "Pune Plant AI server"), None)
    if srv is None:
        srv = req("POST", "/devices/servers", json={"name": "Pune Plant AI server", "url": "http://face-stub:9000",
                                                    "location_ids": [pune]})
        dev["face_server"] = {"id": srv["id"], "url": srv["url"], "webhook_secret": srv.get("webhook_secret")}
    elif not (dev.get("face_server") or {}).get("webhook_secret"):
        sec = req("POST", f"/devices/servers/{srv['id']}/secret")
        dev["face_server"] = {"id": srv["id"], "url": srv["url"], "webhook_secret": sec.get("webhook_secret") or sec.get("secret")}
    dev["default_webhook_secret"] = "e2e-webhook-secret (ATTENDANCE_WEBHOOK_SECRET in docker-compose.e2e.yml)"
    cams = {c["name"]: c for c in req("GET", "/devices/cameras")}
    wanted = [("Pune Gate 1 - Entry", "entry", "rtsp://viewer:Cam%402026@192.168.10.21:554/Streaming/Channels/101"),
              ("Pune Gate 1 - Exit", "exit", "rtsp://viewer:Cam%402026@192.168.10.22:554/Streaming/Channels/101"),
              ("Pune Canteen", "both", "rtsp://viewer:Cam%402026@192.168.10.31:554/Streaming/Channels/101")]
    dev["cameras"] = {}
    for name, direction, url in wanted:
        c = cams.get(name) or req("POST", "/devices/cameras", json={"name": name, "server_id": dev["face_server"]["id"],
                                                                   "location_id": pune, "direction": direction, "url": url})
        dev["cameras"][name] = {"id": c["id"], "direction": c["direction"], "model_camera_id": c.get("model_camera_id"),
                                "site_id": pune}
    # biometric machine at Hyderabad: it says hello over ADMS, then HR gives it its site and turns it on
    serial = "CQZ7234560012"
    req("GET", "/iclock/cdata", params={"SN": serial, "options": "all", "pushver": "2.4.1"}, raw=True)
    m = next(x for x in req("GET", "/devices/biometric") if x["serial"] == serial)
    if not m["is_active"]:
        m = req("PUT", f"/devices/biometric/{m['id']}", json={"name": "Hyderabad Reception (eSSL)", "kind": "essl",
                                                             "location_id": hyd, "direction": "both", "is_active": True})
    dev["biometric"] = {"id": m["id"], "serial": serial, "site_id": hyd, "adms_url": API + "/iclock/cdata",
                        "pins": "employee device_user_id = code without the letter (e.g. H2003 -> 2003)"}
    # a kiosk tablet at Dubai, paired now
    ks = items(req("GET", "/kiosks"))
    k = next((x for x in ks if x["name"] == "Dubai Branch Entrance Kiosk"), None)
    if k is None or not (dev.get("kiosk") or {}).get("token"):
        if k is None:
            k = req("POST", "/kiosks", json={"name": "Dubai Branch Entrance Kiosk", "location_id": dubai})
            code = k["pair_code"]
        else:
            code = req("POST", f"/kiosks/{k['id']}/code")["pair_code"]
        paired = req("POST", "/kiosk/pair", json={"code": code})
        kid = (k.get("kiosk") or k).get("id")
        dev["kiosk"] = {"id": kid, "site_id": dubai, "token": paired["token"], "header": "X-Kiosk-Token"}
    save(devices=dev)
    record(STAGE, "devices", True,
           f"face server {dev['face_server']['id']} (+ secret), cameras {[(n, c['id'], c['direction']) for n, c in dev['cameras'].items()]}, "
           f"biometric {dev['biometric']['id']} ({serial}, active), kiosk {dev['kiosk']['id']} (paired)")


# ─────────────────────────────────────────── import sheets

KINDS = {}


def kinds():
    if not KINDS:
        KINDS.update({k["kind"]: k for k in req("GET", "/imports/kinds")})
    return KINDS


def write_sheet(kind: str, path, rows: list[dict], title: str):
    cols = kinds()[kind]["columns"]
    used = [c for c in cols if c["required"] or any(r.get(c["key"]) not in (None, "") for r in rows)]
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append([c["label"] + (" *" if c["required"] else "") for c in used])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E78")
    for r in rows:
        ws.append([r.get(c["key"], "") for c in used])
    for i, c in enumerate(used, 1):
        width = max(len(str(c["label"])), *(len(str(r.get(c["key"], ""))) for r in rows)) + 2
        ws.column_dimensions[ws.cell(1, i).column_letter].width = min(width, 45)
    ws.freeze_panes = "B2"
    wb.save(path)
    return path


def employee_rows():
    rows = []
    for p in D.P:
        r = {"employee_code": p["code"], "name": p["name"], "email": p["email"], "phone": p["phone"], "role": p["role"],
             "designation": p["designation"], "department": p["department"], "site": p["site"],
             "division": {"Pune Plant": "Plant Operations", "Hyderabad Office": "Corporate"}.get(p["site"], "Gulf Operations"),
             "manager_code": p["manager"] or "", "shift": p["shift"], "employment_type": p["employment_type"],
             "pay_basis": p["pay_basis"], "join_date": p["join"], "nationality": p["nationality"],
             "skill_grade": p["skill"] or "", "device_user_id": p["device_user_id"], "language": p["language"],
             "outdoor": "yes" if p.get("outdoor") else "", "ramadan_hours": "yes" if p["site"] == D.DX else "",
             "agency": state["agency"]["name"] if p.get("agency") else ""}
        if p["pay_basis"] == "daily":
            r["pay_rate"] = p["amount"]
        elif p.get("structure"):
            r["salary_structure"], r["ctc"] = p["structure"], p["amount"]
        else:
            r["monthly_salary"] = p["amount"]
        for k in ("uan", "pf_number", "esic_ip", "pan", "bank_name", "bank_account", "bank_ifsc", "payment_mode",
                  "wps_person_id", "iban", "bank_routing_code"):
            r[k] = p.get(k, "")
        rows.append(r)
    rows.append({"employee_code": "P1002", "manager_code": "P1001"})      # Carol (demo) now reports to the Plant Head
    return rows


def error_rows():
    return [
        {"employee_code": "X9001", "name": "Kunal Deshmukh", "email": "kunal.deshmukh@shreeji-auto.example",
         "site": "Pune Plant", "department": "Production", "pay_basis": "daily", "pay_rate": 700, "join_date": "2026-11-20"},
        {"employee_code": "X9002", "name": "Wrong Email Domain", "email": "wrong.domain@shreeji-auto.test",
         "phone": "98-ABC-1234", "pan": "ABC123", "site": "Pune Plant"},
        {"employee_code": "X9003", "name": "Unknown Manager", "manager_code": "P9999", "monthly_salary": "fifteen thousand",
         "site": "Nashik Plant", "join_date": "31-02-2026"},
        {"employee_code": "X9004", "name": "Daily No Rate", "pay_basis": "daily", "bank_ifsc": "HDFC123",
         "bank_account": "12AB", "uan": "12345", "shift": "D shift", "nationality": "India"},
        {"employee_code": "X9001", "name": "Duplicate Code", "email": "kunal.deshmukh@shreeji-auto.example",
         "employment_type": "permanent", "language": "mr"},
    ]


def _ytd(gross, basic, hra, pf, esi, female, site):
    if site == D.PU:
        pt = 0 if female and gross <= 25000 else 0 if gross <= 7500 else 175 if gross <= 10000 else 200
    else:
        pt = 0 if gross <= 15000 else 150 if gross <= 20000 else 200
    taxable = gross * 12 - 75000
    tax = 0.0
    if taxable > 1200000:
        for lo, hi, rate in ((400000, 800000, .05), (800000, 1200000, .10), (1200000, 1600000, .15),
                             (1600000, 2000000, .20), (2000000, 2400000, .25), (2400000, 1e12, .30)):
            tax += max(0, min(taxable, hi) - lo) * rate
    return {"gross": round(gross, 2), "basic": round(basic, 2), "hra": round(hra, 2), "pf": round(pf), "esi": esi,
            "pt": pt, "tds": round(tax * 1.04 / 12)}


def ytd_rows():
    """April-September 2026 from the 'old payroll' for India people (not agency staff) who had joined by then."""
    rows, calc, rnd = [], {}, random.Random(7)
    ent = state["entities"]["india"]
    people = [p for p in D.P if p["site"] != D.DX and not p.get("agency")]
    people += [{"code": d["code"], "name": e, "gender": d["gender"], "site": D.PU if d["site"] == "pune" else D.HY,
                "join": d["join"], "pay_basis": "monthly", "structure": D.STAFF, "amount": d["ctc"],
                "employment_type": "full_time"} for e, d in D.DEMO.items()]
    for p in people:
        for m in range(4, 10):
            if date.fromisoformat(p["join"]) > date(2026, m, 1):
                continue
            female = p["gender"] == "female"
            if p["pay_basis"] == "daily":
                g = p["amount"] * (26 - rnd.randint(0, 2))
                v = _ytd(g, g, 0, 0.12 * min(g, 15000), math.ceil(0.0075 * g), female, p["site"])
            elif p["employment_type"] == "intern":
                v = _ytd(p["amount"], p["amount"], 0, 0, 0, female, p["site"])
            else:
                key = (p["structure"], p["amount"], p["site"])
                if key not in calc:
                    calc[key] = req("POST", "/salary/calculator", json={
                        "structure_id": state["structures"][p["structure"]], "ctc_annual": p["amount"], "entity_id": ent,
                        "state": "Maharashtra" if p["site"] == D.PU else "Telangana"})
                c = calc[key]
                v = _ytd(c["gross"], c["basic"], c["hra"], c["employee_pf"], c["employee_esi"], female, p["site"])
            rows.append({"employee_code": p["code"], "month": f"2026-{m:02d}", **v})
    return rows


def leave_rows():
    rows, rnd = [], random.Random(8)
    for p in D.P + [{"code": d["code"], "site": "x", "join": d["join"], "employment_type": "full_time"} for d in D.DEMO.values()]:
        if p.get("agency"):
            continue
        joined = date.fromisoformat(p["join"])
        share = 1.0 if joined.year < 2026 else (12 - joined.month + 1) / 12
        if p["site"] == D.DX:
            plan = [("earned", 30, 6), ("sick", 15, 0)]
        elif p["employment_type"] == "intern":
            plan = [("casual", 6, 0)]
        else:
            plan = [("earned", 15, 8), ("casual", 12, 0), ("sick", 6, 0)]
        for lt, total, carry in plan:
            carried = rnd.randint(0, carry) if joined.year < 2026 else 0
            tot = round(total * share * 2) / 2 + carried
            used = min(tot, rnd.randint(0, int(tot * 0.6)) if joined < date(2026, 9, 1) else 0)
            rows.append({"employee_code": p["code"], "leave_type": lt, "year": 2026, "total_days": tot,
                         "used_days": used, "carried_days": carried})
    return rows


def allowance_rows():
    return [{"employee_code": p["code"], "kind": k, "amount": a, "effective_from": p["join"]}
            for p in D.P if p.get("allow") for k, a in p["allow"].items()]


def loan_rows():
    return [{"employee_code": c, "kind": k, "balance": b, "instalment": i, "start": s, "reason": r}
            for c, k, b, i, s, r in D.LOANS]


def asset_rows():
    return [{"tag": t, "category": c, "name": n, "serial": s or "", "site": site, "purchase_date": d, "cost": cost,
             "supplier": sup, "invoice_no": f"INV/{d[:4]}/{i + 101:04d}", "warranty_end": w or "", "condition": cond,
             "holder_code": h or ""}
            for i, (t, c, n, s, site, d, cost, sup, w, cond, h) in enumerate(D.ASSETS)]


def check(kind, path):
    return upload(f"/imports/{kind}/check", path)


def save_report(view, stem):
    (IMPORT_DIR / f"{stem}.json").write_text(json.dumps(view, indent=2), encoding="utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "Errors"
    ws.append(["Row", "Column", "Message"])
    for e in view.get("errors", []):
        ws.append([e["row"], e["column"], e["message"]])
    ws2 = wb.create_sheet("Warnings")
    ws2.append(["Row", "Column", "Message"])
    for w in view.get("warnings", []):
        ws2.append([w["row"], w["column"], w["message"]])
    p = IMPORT_DIR / f"{stem}.xlsx"
    wb.save(p)
    return p


@safe("import template")
def template():
    out = folder("templates")
    files = []
    for k in kinds():
        r = req("GET", f"/imports/{k}/template.xlsx", raw=True)
        p = out / f"Import_{k}.xlsx"
        p.write_bytes(r.content)
        files.append(p)
    record(STAGE, "import templates downloaded", all(p.stat().st_size > 1000 for p in files),
           f"{len(files)} templates", files)


@safe("import sheets prepared and checked")
def prepare_sheets():
    report, files = {}, []
    builders = {"employees": employee_rows, "leave_balances": leave_rows, "loans": loan_rows, "ytd": ytd_rows,
                "allowances": allowance_rows, "assets": asset_rows}
    existing_codes = {e.get("employee_code") for e in req("GET", "/employees", params={"include_inactive": "true"})}
    imported = all(p["code"] in existing_codes for p in D.P)
    for kind, build in builders.items():
        path = IMPORT_DIR / FILES[kind]
        write_sheet(kind, path, build(), kinds()[kind]["label"])
        view = check(kind, path)
        rp = save_report(view, f"check_{path.stem}")
        files += [path, rp]
        # before the employees exist, the only acceptable errors are "no employee with code ..."
        other = [e for e in view["errors"] if "import the employees first" not in e["message"]
                 and not ("No active employee with code" in e["message"])]
        report[kind] = {"rows": view["rows"], "ok_rows": view["ok_rows"], "error_rows": view["error_rows"],
                        "creates": view["creates"], "updates": view["updates"], "warnings": len(view["warnings"]),
                        "errors_other_than_missing_people": len(other)}
        ok = not other if not imported or kind != "employees" else not view["errors"]
        record(STAGE, f"check {FILES[kind]}", ok,
               f"{view['rows']} rows: {view['ok_rows']} ok ({view['creates']} new, {view['updates']} updates), "
               f"{view['error_rows']} with errors"
               + (f" ({len(view['errors']) - len(other)} only because the employees are not imported yet)" if kind != "employees" else "")
               + f", {len(view['warnings'])} warnings" + (f"; OTHER ERRORS: {other[:5]}" if other else ""), [path, rp])
    bad = IMPORT_DIR / "00_employees_with_errors.xlsx"
    write_sheet("employees", bad, error_rows(), "Employees (with errors)")
    view = check("employees", bad)
    rp = save_report(view, "check_00_employees_with_errors")
    cols = sorted({e["column"] for e in view["errors"]})
    row5 = {e["column"] for e in view["errors"] if e["row"] == 5}
    if "UAN (PF)" in row5 and not {"IFSC", "Bank account"} & row5:
        bug(STAGE, "Import check reports only the first bad statutory / bank field of a row",
            {"POST": "/api/imports/employees/check", "file": str(bad),
             "row 5": {"uan": "12345", "bank_ifsc": "HDFC123", "bank_account": "12AB"}},
            {"status": 200, "errors_row_5": sorted(row5)},
            "Every bad field reported at once (UAN, IFSC and Bank account), so HR fixes the sheet in one pass; "
            "StatutoryIn.formats raises on the first failing field only.")
    record(STAGE, "check with errors (error report)", view["error_rows"] >= 4 and view["ok_rows"] >= 1,
           f"{view['rows']} rows, {view['ok_rows']} ok, {view['error_rows']} with errors, {len(view['errors'])} errors "
           f"in columns {cols}", [bad, rp])
    save(import_files={k: str(IMPORT_DIR / f) for k, f in FILES.items()},
         import_files_with_errors=str(bad), import_check=report)


# ─────────────────────────────────────────── --import: the imports and what follows

def run_import(kind):
    r = upload(f"/imports/{kind}", IMPORT_DIR / FILES[kind], {"mode": "valid_only"})
    record(STAGE, f"import {FILES[kind]}", r["skipped"] == 0,
           f"batch {r['batch_id']}: {r['created']} created, {r['updated']} updated, {r['skipped']} skipped"
           + (f"; errors {r['errors'][:5]}" if r["errors"] else ""))
    batches = dict(state.get("import_batches", {}))
    batches[kind] = r["batch_id"]
    save(import_batches=batches)
    return r


def credentials(batch_id):
    out = folder("accounts")
    ok, r = try_req("GET", f"/imports/batches/{batch_id}/credentials.xlsx", raw=True)
    if not ok:
        record(STAGE, "credentials sheet", False, f"{r}")
        return {}
    p = out / f"Logins_import_{batch_id}.xlsx"
    p.write_bytes(r.content)
    (out / "login_sheet_employees.xlsx").write_bytes(r.content)     # the name stage 2 reads
    rows = list(load_workbook(io.BytesIO(r.content)).active.iter_rows(min_row=4, values_only=True))
    creds = {row[0]: (row[2], row[3]) for row in rows if row and row[0]}
    again = try_req("GET", f"/imports/batches/{batch_id}/credentials.xlsx", raw=True)
    record(STAGE, "credentials sheet", len(creds) > 0 and not again[0] and again[1].status == 410,
           f"{len(creds)} temporary logins saved; a second download is refused ({getattr(again[1], 'status', '?')})", [p])
    return creds


def set_password(login_id, temp):
    tok = login(login_id, temp, fresh=True)
    r = req("POST", "/auth/change-password", token=tok, json={"current_password": temp, "new_password": PASSWORD})
    return r


def representatives(creds, emp_by_code):
    import secrets
    works = {}
    for code in D.REPRESENTATIVES:
        p, e = D.BY_CODE[code], emp_by_code[code]
        login_id = p["email"] or code
        try:
            login(login_id, PASSWORD, fresh=True)
            works[code] = login_id
            continue
        except ApiError:
            pass
        try:
            if code in creds:
                set_password(creds[code][0], creds[code][1])
            else:
                interim = "Tmp-" + secrets.token_urlsafe(9)
                req("PUT", f"/employees/{e['id']}/password", json={"new_password": interim})
                set_password(login_id, interim)
            login(login_id, PASSWORD, fresh=True)
            works[code] = login_id
        except ApiError as err:
            record(STAGE, f"password for {code}", False, str(err))
    logins = {code: {"login": works[code], "name": D.BY_CODE[code]["name"], "role": D.BY_CODE[code]["designation"]}
              for code in works}
    save(logins={**state.get("logins", {}), **logins, "password": PASSWORD})
    record(STAGE, "representative logins (common password)", len(works) == len(D.REPRESENTATIVES),
           f"{len(works)}/{len(D.REPRESENTATIVES)} sign in with {PASSWORD}: {list(works.values())}")


def after_import(opening: bool = True):
    emps = req("GET", "/employees", params={"include_inactive": "true"})
    by_code = {e["employee_code"]: e for e in emps if e.get("employee_code")}
    save(employees={c: e["id"] for c, e in by_code.items()})
    for p in D.P:                                         # DOB and gender are not import columns
        e = by_code.get(p["code"])
        if e and not e.get("gender"):
            req("PUT", f"/employees/{e['id']}", json={"date_of_birth": p["dob"], "gender": p["gender"]})
    po, uhr = by_code[D.PAYROLL_OFFICER], by_code[D.UAE_HR]
    if po.get("hr_role") != "payroll":
        req("PUT", f"/employees/{po['id']}", json={"role": "admin", "hr_role": "payroll"})
    if uhr["role"] != "admin":
        req("PUT", f"/employees/{uhr['id']}", json={"role": "admin"})
    acc = req("PUT", f"/org/hr-access/{uhr['id']}", json={"scopes": [{"entity_id": state["entities"]["uae"]}]})
    record(STAGE, "HR roles", True, f"{po['name']} = HR sub-role payroll; {uhr['name']} = HR limited to "
                                    f"{[s['entity'] for s in acc['scopes']]}")
    batch = state.get("import_batches", {}).get("employees")
    creds = credentials(batch) if batch else {}
    representatives(creds, by_code)
    heads = {"Production": "P1002", "Quality": "P1004", "Maintenance": "P1003", "Stores & Logistics": "P1005",
             "Engineering": "H2012", "HR & Admin": "H2001", "Finance & Accounts": "H2002", "Sales & Marketing": "H2009",
             "IT": "H2007", "Gulf Sales": "D3001"}
    for dep, code in heads.items():
        req("PUT", f"/departments/{state['departments'][dep]}", json={"head_id": by_code[code]["id"]})
    record(STAGE, "department heads", True, json.dumps(heads))
    ok, r = try_req("PUT", "/salary/employees/1/structure", as_=(D.BY_CODE[D.PAYROLL_OFFICER]["email"], PASSWORD),
                    json={"structure_id": state["structures"][D.STAFF], "from_month": "2026-04",
                          "ctc_annual": D.DEMO[ADMIN[0]]["ctc"], "note": "Set by the payroll officer"})
    record(STAGE, "HR Head's own structure set by the payroll officer", ok, str(r)[:300])
    admin = by_code[D.DEMO[ADMIN[0]]["code"]]
    try:
        demo_statutory(admin, D.DEMO[ADMIN[0]], as_=(D.BY_CODE[D.PAYROLL_OFFICER]["email"], PASSWORD))
        record(STAGE, "HR Head's own statutory and bank set by the payroll officer", True, admin["name"])
    except ApiError as err:
        record(STAGE, "HR Head's own statutory and bank set by the payroll officer", False, str(err))
    for kind in ("leave_balances", "loans", "ytd", "allowances", "assets") if opening else ():
        try:
            run_import(kind)
        except ApiError as e:
            record(STAGE, f"import {FILES[kind]}", False, str(e))
    verify()


def verify():
    emps = req("GET", "/employees")
    sites = {v: k for k, v in state["sites"].items()}
    per_site, per_dep = {}, {}
    for e in emps:
        per_site[sites.get(e["location_id"], e["location_id"])] = per_site.get(sites.get(e["location_id"], e["location_id"]), 0) + 1
        per_dep[e["department"]] = per_dep.get(e["department"], 0) + 1
    record(STAGE, "read-back: headcount", len(emps) >= 60, f"{len(emps)} active; per site {per_site}; per dept {per_dep}")
    by_code = {e["employee_code"]: e for e in emps if e.get("employee_code")}
    notes = []
    for code in ("P1012", "P1013", "H2003", "D3006"):
        st = req("GET", f"/compliance/employees/{by_code[code]['id']}/statutory")
        notes.append(f"{code}: UAN {st['uan']} ESIC {st['esic_ip']} PAN {st['pan']} {st['bank_name']} "
                     f"{st['bank_ifsc'] or ''} {st['bank_account']} IBAN {st['iban']} WPS {st['wps_person_id']}")
    record(STAGE, "read-back: statutory and bank", True, " | ".join(notes))
    sal = req("GET", f"/salary/employees/{by_code['P1013']['id']}")
    record(STAGE, "read-back: structure assigned", bool(sal), json.dumps(sal, default=str)[:400])
    alw = req("GET", f"/gulf/employees/{by_code['D3001']['id']}/allowances")
    record(STAGE, "read-back: Gulf allowances", bool(alw), json.dumps(alw, default=str)[:300])
    bal = req("GET", f"/leaves/balance/{by_code['P1012']['id']}")
    record(STAGE, "read-back: leave balance", bool(bal), json.dumps(bal, default=str)[:300])


def main():
    messaging()
    general_shift()
    entities()
    sites()
    departments()
    shifts()
    grades()
    agency()
    demo_logins()
    holidays()
    devices()
    template()
    prepare_sheets()
    if "--import" in sys.argv:
        r = run_import("employees")
        if r["created"] or r["updated"]:
            after_import()
    elif "--after-browser" in sys.argv:
        after_import(opening=False)
    print(json.dumps({k: v for k, v in load_state().items() if k not in ("import_check",)}, indent=1, default=str)[:3000])


if __name__ == "__main__":
    main()
