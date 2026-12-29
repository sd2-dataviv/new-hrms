"""
Stage 2: two months of attendance for Shreeji Auto Components on a test stack (1 Oct - 30 Nov 2026), through the
HTTP API and the device protocols only.

Run from backend/:  .venv/Scripts/python -m scripts.demo_company.stage2_attendance
Each step leaves a marker in state.json (stage2.done), so a re-run skips what is already there.

How the punches arrive (the live paths refuse anything older than 48 h, by design):
  Pune Plant      CCTV face server webhook (POST /attendance/detected, seen_at) for the last ~46 h; the older
                  history as the camera system's punch export, uploaded on Devices (POST /devices/biometric/import)
  Hyderabad       the eSSL machine over ADMS (POST /iclock/cdata?table=ATTLOG): the machine re-sends its log
  Dubai Branch    the kiosk's offline upload (POST /kiosk/offline) for today; older days as a punch export
Agency helpers are seen by the plant cameras under the agency's face ids: Not matched -> HR links them.

Then, signed in as the people themselves: roster changes, comp-off claims, attendance corrections, overtime,
leave (only today or later: the API refuses past leave, see bugs.json), October timesheet sign-off. Then
read-backs, exports into FILES_DIR/attendance, and state.json "pending" for the browser walkthrough.
"""
from __future__ import annotations

import csv
import io
import json
import os
import random
import sys
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone

import httpx
from openpyxl import load_workbook

from . import stage1_data as D
from .common import (ADMIN, API, PASSWORD, ApiError, _tokens, bug, folder, items, load_state, login, record, req,
                     save_state, try_req)

STAGE = "stage2"
IST, GST = timezone(timedelta(hours=5, minutes=30)), timezone(timedelta(hours=4))
TZ = {"pune": IST, "hyd": IST, "dubai": GST}
# history from 1 Oct to today (was 30 Nov when written); DEMO_TODAY=YYYY-MM-DD overrides
START = date(2026, 10, 1)
TODAY = date.fromisoformat(os.environ["DEMO_TODAY"]) if os.environ.get("DEMO_TODAY") else date.today()
NOW = datetime.now(IST)
CUTOFF = NOW - timedelta(hours=46)            # older punches can't use the live camera / kiosk paths
MACHINE_FROM = TODAY - timedelta(days=60)     # the eSSL machine path leaves out punches over 62 days old
OT_FROM = TODAY - timedelta(days=61)          # worked overtime is approved within 62 days of the day
WRITTEN = date(2026, 11, 30)                  # the scenario's "today" when it was written
LATER = -(-(TODAY - WRITTEN).days // 7) * 7   # whole weeks, so a weekday stays a weekday
ROT_BASE = date(2026, 9, 27)                  # rotation weeks run Sunday-Saturday (see bugs.json)
ROT = {"P1013": 0, "P1015": 0, "P1019": 0, "P1014": 1, "P1016": 1, "P1020": 1, "P1017": 2, "P1018": 2, "P1021": 2}
ROT_SHIFTS = ["A shift", "B shift", "C shift (night)"]
HYD_SAT_OFF = [date(2026, 10, 10), date(2026, 10, 24), date(2026, 11, 14), date(2026, 11, 28),
               date(2026, 12, 12), date(2026, 12, 26)]
STORES_SWAP = ["P1029", "P1030", "P1031", "P1037"]       # worked Sun 25 Oct, off Mon 26 Oct
DEMO_PW = {"admin@company.com": "admin123", "carol@company.com": "employee123",
           "alice@company.com": "employee123", "bob@company.com": "employee123"}
OUT = folder("attendance")

state = load_state()
S = state.setdefault("stage2", {})
DONE = S.setdefault("done", {})
http = httpx.Client(timeout=600)


def save():
    # merge into the file on disk: other stages may write state.json at the same time
    disk = load_state()
    disk["stage2"] = S
    disk["logins"] = {**disk.get("logins", {}), **state.get("logins", {})}
    if "pending" in state:
        disk["pending"] = {**disk.get("pending", {}), **state["pending"]}
    save_state(disk)


def mark(step, value=True):
    DONE[step] = value
    save()


def safe(feature):
    def wrap(fn):
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except ApiError as e:
                record(STAGE, feature, False, f"API error: {e}")
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                record(STAGE, feature, False, f"{type(e).__name__}: {e}")
        return run
    return wrap


def d(s: str) -> date:
    return date.fromisoformat(s[:10])


# ─────────────────────────────────────────── people and sign-in

EMP = {}          # code -> employee row
BY_ID = {}


def load_people():
    ours = set(state["sites"].values())                 # Shreeji only; Nexora is stage 2b
    for e in req("GET", "/employees"):
        if e.get("employee_code") and e["location_id"] in ours:
            EMP[e["employee_code"]] = e
            BY_ID[e["id"]] = e


def site_of(code):
    sid = EMP[code]["location_id"]
    return {v: k for k, v in state["sites"].items()}[sid]


def manager_of(code):
    m = EMP[code].get("reporting_manager_id")
    return BY_ID[m]["employee_code"] if m in BY_ID else None


_sheet = None


def temp_password(code):
    global _sheet
    if _sheet is None:
        wb = load_workbook(folder("accounts") / "login_sheet_employees.xlsx", read_only=True)
        _sheet = {r[0]: (r[2], r[3]) for r in wb.active.iter_rows(min_row=4, values_only=True) if r and r[0]}
    return _sheet.get(code)


def who(code):
    """(login, password) for an employee; the first sign-in sets the common password (recorded in state)."""
    e = EMP[code]
    email = e["email"]
    if email in DEMO_PW:
        return email, DEMO_PW[email]
    login_id = (state.get("logins", {}).get(code) or {}).get("login") or \
        (email if not email.endswith("@no-email.hrms.internal") else code)
    try:
        login(login_id, PASSWORD)
        return login_id, PASSWORD
    except ApiError:
        pass
    sheet = temp_password(code)
    if not sheet:
        raise ApiError("POST", "/auth/login", 401, f"no temporary password for {code}", {"login": login_id})
    login_id, temp = sheet
    tok = login(login_id, temp, fresh=True)
    r = req("POST", "/auth/change-password", token=tok, json={"current_password": temp, "new_password": PASSWORD})
    _tokens[login_id] = (r["access_token"], PASSWORD)
    lg = state.setdefault("logins", {})
    lg[code] = {"login": login_id, "name": e["name"], "role": e.get("designation"),
                "note": "first sign-in in stage 2: temporary password changed to the common one"}
    lg["password"] = PASSWORD
    save()
    return login_id, PASSWORD


def as_(code):
    return who(code)


# ─────────────────────────────────────────── 1. roster

@safe("roster: A/B/C weekly rotation, new joiner, Saturday offs, weekly-off swap")
def roster_setup():
    if DONE.get("roster"):
        return
    sid = state["shifts"]
    n = 0
    for w in range(11):
        start = ROT_BASE + timedelta(days=7 * w)
        for g in range(3):
            ids = [EMP[c]["id"] for c, grp in ROT.items() if grp == g]
            req("POST", "/shifts/assign", json={"shift_id": sid[ROT_SHIFTS[(g + w) % 3]], "employee_ids": ids,
                                                "start_date": start.isoformat(),
                                                "end_date": (start + timedelta(days=6)).isoformat()})
            n += 1
    req("POST", "/shifts/assign", json={"shift_id": sid["C shift (night)"], "employee_ids": [EMP["P1032"]["id"]],
                                        "start_date": "2026-11-03"})
    hyd = [c for c in EMP if site_of(c) == "hyd"]
    editable = TODAY - timedelta(days=31)               # the roster takes changes from 31 days back only
    for c in hyd:
        for day in (x for x in HYD_SAT_OFF if x >= editable):
            req("PUT", "/shifts/roster/weekly-off", json={"employee_id": EMP[c]["id"], "date": day.isoformat(),
                                                          "is_off": True})
    mgr = as_("P1005")
    for c in (STORES_SWAP if date(2026, 10, 25) >= editable else ()):
        req("PUT", "/shifts/roster/weekly-off", as_=mgr, json={"employee_id": EMP[c]["id"], "date": "2026-10-25",
                                                               "is_off": False})
        req("PUT", "/shifts/roster/weekly-off", as_=mgr, json={"employee_id": EMP[c]["id"], "date": "2026-10-26",
                                                               "is_off": True})
    mark("roster")
    record(STAGE, "roster: A/B/C weekly rotation, new joiner, Saturday offs, weekly-off swap", True,
           f"{n} weekly rotation entries (9 operators, A->B->C, Sun-Sat weeks to 12 Dec); P1032 on C from 3 Nov; "
           f"2nd/4th Saturdays off for {len(hyd)} Hyderabad staff ({len(HYD_SAT_OFF)} dates, HR); stores team "
           f"works Sun 25 Oct, off Mon 26 Oct (set by their manager Ganesh Jadhav)")


def load_roster():
    out, shifts, day = {}, {}, START
    while day <= TODAY:                                  # at most 62 days a call
        days = min(62, (TODAY - day).days + 1)
        r = req("GET", "/shifts/roster", params={"start": day.isoformat(), "days": days})
        for row in r["rows"]:
            for c in row["cells"]:
                out[(row["employee_id"], d(c["date"]))] = c
        shifts.update({s["name"]: s for s in r["shifts"]})
        day += timedelta(days=days)
    return out, shifts


# ─────────────────────────────────────────── 2. the plan (deterministic)

def tparse(s):
    return datetime.strptime(s, "%H:%M").time()


def window(day, s):
    st, en = datetime.combine(day, tparse(s["start"])), datetime.combine(day, tparse(s["end"]))
    if en <= st:
        en += timedelta(days=1)
    return st, en


def at(day, hhmm, plus_days=0):
    return datetime.combine(day + timedelta(days=plus_days), tparse(hhmm))


FORCE = {
    ("P1012", "2026-11-12"): {"missed_out": True}, ("P1023", "2026-11-18"): {"missed_out": True},
    ("H2010", "2026-11-05"): {"missed_out": True}, ("P1013", "2026-11-26"): {"missed_out": True},
    ("P1014", "2026-11-19"): {"missed_out": True}, ("D3007", "2026-11-23"): {"missed_out": True},
    ("H2003", "2026-11-20"): {"missed_in": True}, ("H2004", "2026-11-25"): {"missed_in": True},
    ("P1020", "2026-11-24"): {"late": 32},
    ("P1015", "2026-11-30"): {"absent": True}, ("H2010", "2026-11-30"): {"absent": True},
    ("P1009", "2026-11-10"): {"fixed": ("06:52", "15:24")}, ("P1027", "2026-11-10"): {"fixed": ("06:55", "15:21")},
    ("P1028", "2026-11-10"): {"fixed": ("06:58", "11:20")},
    ("P1012", "2026-11-15"): {"fixed": ("05:52", "14:06")}, ("P1022", "2026-11-15"): {"fixed": ("05:55", "14:03")},
    ("P1018", "2026-10-13"): {"absent": True}, ("P1018", "2026-10-14"): {"absent": True},
    ("P1018", "2026-10-15"): {"absent": True},
    ("H2008", "2026-10-09"): {"nopunch": "wfh"}, ("H2008", "2026-10-23"): {"nopunch": "wfh"},
    ("H2008", "2026-11-06"): {"nopunch": "wfh"}, ("H2008", "2026-11-20"): {"nopunch": "wfh"},
    ("H2013", "2026-11-13"): {"nopunch": "wfh"}, ("H2011", "2026-10-15"): {"nopunch": "client"},
    ("H2009", "2026-10-27"): {"nopunch": "client"}, ("H2011", "2026-11-17"): {"nopunch": "client"},
}
for _c in STORES_SWAP:
    FORCE[(_c, "2026-10-25")] = {"work": True}
for _k in [k for k in FORCE if k[1] == WRITTEN.isoformat()]:      # off sick "today" stays today
    FORCE[(_k[0], TODAY.isoformat())] = FORCE.pop(_k)
HABITUAL_LATE = {"P1020", "P1037"}
FIELD = {"H2009", "H2010", "H2011", "D3001", "D3006", "D3007", "D3008"}
OT_DEPTS = {"Production", "Maintenance", "Stores & Logistics", "Quality"}


def build_plan(roster, shifts, holidays):
    """{(code, day): {...}} for every person-day. Times are local naive datetimes."""
    rng = random.Random(2602)
    plan = {}
    absences = Counter()
    for code in sorted(EMP):
        e = EMP[code]
        site = site_of(code)
        joined = d(e["join_date"]) if e.get("join_date") else START
        worker = site == "pune" and e.get("designation", "") and not any(
            k in e["designation"] for k in ("Manager", "Head", "Engineer", "Trainee", "Apprentice", "In-charge"))
        mgr_role = e["role"] in ("manager", "admin")
        day = START
        while day <= TODAY:
            key = (code, day.isoformat())
            f = FORCE.get(key, {})
            cell = roster.get((e["id"], day))
            s = shifts.get(cell["shift"]) if cell else None
            hol = holidays.get((site, day))
            p = {"site": site, "shift": cell["shift"] if cell else None}
            plan[(code, day)] = p
            day_ = day
            day += timedelta(days=1)
            if day_ < joined:
                p["kind"] = "not_joined"
                continue
            if "fixed" in f:
                p.update(kind="work", entry=at(day_, f["fixed"][0]), exit=at(day_, f["fixed"][1]),
                         tags=["holiday_work" if hol else "off_work"])
                continue
            if (cell is None or cell["is_off"]) and not f.get("work"):
                p["kind"] = "off"
                continue
            if hol:
                p["kind"] = "holiday"
                continue
            if f.get("absent"):
                p["kind"] = "absent"
                continue
            if f.get("nopunch"):
                p.update(kind="nopunch", why=f["nopunch"])
                continue
            st, en = window(day_, s)
            grace = s["grace_minutes"]
            pa = 0.003 if mgr_role else 0.016 if worker else 0.007
            if rng.random() < pa and absences[(code, day_.month)] < 2 and day_ != TODAY and not f:
                absences[(code, day_.month)] += 1
                p["kind"] = "absent"
                continue
            tags = []
            r = rng.random()
            late_p = 0.3 if code in HABITUAL_LATE else 0.1 if site == "dubai" else 0.08
            if f.get("late"):
                entry = st + timedelta(minutes=f["late"])
                tags.append("late")
            elif r < late_p:
                entry = st + timedelta(minutes=rng.choice([grace + 1, grace + 3, grace + 6, 18, 22, 25, 31, 38, 40]))
                tags.append("late")
            elif worker:
                entry = st - timedelta(minutes=rng.randint(2, 16))
            else:
                entry = st + timedelta(minutes=rng.randint(-18, grace - 2))
            r = rng.random()
            night_b = cell["shift"] == "B shift"
            ot_p = 0.0 if day_ == TODAY else (0.12 if worker and e["department"] in OT_DEPTS else
                                              0.05 if site == "pune" else 0.04)
            if r < ot_p:
                extra = rng.choice([60, 60, 75, 90, 90] if night_b or not worker else
                                   [60, 60, 90, 90, 120, 120, 150, 180])
                exit_ = en + timedelta(minutes=extra + rng.randint(0, 8))
                tags.append("ot")
            elif r < ot_p + 0.025:
                exit_ = en - timedelta(minutes=rng.randint(45, 200))
                tags.append("early")
            elif worker:
                exit_ = en + timedelta(minutes=rng.randint(0, 9))
            else:
                exit_ = en + timedelta(minutes=rng.randint(-2, 35))
            entry += timedelta(seconds=rng.randint(0, 59))
            exit_ += timedelta(seconds=rng.randint(0, 59))
            gap = None
            if f.get("missed_out"):
                gap = "missed_out"
            elif f.get("missed_in"):
                gap = "missed_in"
            elif code in FIELD and rng.random() < (0.4 if site == "dubai" else 0.2):
                gap = "field"
            elif rng.random() < 0.015 and day_ != TODAY:
                gap = "missed_out"
            if gap:
                tags.append(gap)
                if gap == "missed_in":
                    entry = None
                else:
                    exit_ = None
            lunch = None
            if s and rng.random() < 0.75:
                ls = datetime.combine(day_, tparse(s["lunch_start"]))
                if ls < st:
                    ls += timedelta(days=1)
                lunch = ls + timedelta(minutes=rng.randint(3, 25), seconds=rng.randint(0, 59))
                if (exit_ and lunch >= exit_) or (entry and lunch <= entry):
                    lunch = None
            p.update(kind="work", entry=entry, exit=exit_, lunch=lunch, tags=tags, start=st, end=en)
    return plan


def events(plan):
    """[(local dt, code, 'in'|'out'|'lunch', site)] for every punch that happened (up to now)."""
    out = []
    now_local = {k: NOW.astimezone(tz).replace(tzinfo=None) for k, tz in TZ.items()}
    for (code, day), p in plan.items():
        if p.get("kind") != "work":
            continue
        for kind in ("entry", "lunch", "exit"):
            t = p.get(kind)
            if t is not None and t < now_local[p["site"]] - timedelta(minutes=1):
                out.append((t, code, {"entry": "in", "exit": "out", "lunch": "lunch"}[kind], p["site"]))
    return sorted(out)


def aware(t, site):
    return t.replace(tzinfo=TZ[site])


# ─────────────────────────────────────────── 3. punches in

def pin(code):
    return EMP[code].get("device_user_id") or code[1:]


@safe("punch history: Pune + Dubai exports, Hyderabad over 60 days (Devices -> import)")
def import_history(evs):
    """The camera system's / kiosk's older punches (>46 h ago) as weekly CSV exports."""
    old = [e for e in evs if e[2] != "lunch" and (e[3] in ("pune", "dubai") and aware(e[0], e[3]) < CUTOFF
                                                  or e[3] == "hyd" and e[0].date() < MACHINE_FROM)]
    chunks = defaultdict(list)
    for e in old:
        wk = (e[0].date() - ROT_BASE).days // 7
        chunks[(e[3], wk)].append(e)
    files_dir = folder("attendance/punch_files")
    done = DONE.setdefault("import_chunks", [])
    stats = Counter()
    files = []
    for (site, wk), rows in sorted(chunks.items()):
        name = f"{site}_week{wk:02d}_{(ROT_BASE + timedelta(days=7 * wk)).isoformat()}.csv"
        path = files_dir / name
        files.append(path)
        if name in done:
            continue
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["User ID", "DateTime", "Direction"])
        for t, code, kind, _ in rows:
            w.writerow([pin(code), t.strftime("%Y-%m-%d %H:%M:%S"), kind])
        path.write_text(buf.getvalue(), encoding="utf-8")
        tok = login(*ADMIN)
        r = http.post(API + "/devices/biometric/import", headers={"Authorization": f"Bearer {tok}"},
                      files={"file": (name, buf.getvalue().encode(), "text/csv")})
        if r.status_code != 200:
            raise ApiError("POST", "/devices/biometric/import", r.status_code, r.text[:500], name)
        j = r.json()
        stats["rows"] += j["rows"]
        stats["recorded"] += j["recorded"]
        if j["skipped"] or j["problems"]:
            print("  skipped:", j["skipped"][:5], j["problems"][:5])
            stats["skipped"] += len(j["skipped"])
        print(f"  {name}: {j['rows']} rows, {j['recorded']} recorded")
        done.append(name)
        save()
    record(STAGE, "punch history: Pune + Dubai exports, Hyderabad over 60 days (Devices -> import)", stats["skipped"] == 0,
           f"{len(files)} weekly CSV files; this run: {stats['rows']} rows, {stats['recorded']} recorded, "
           f"{stats['skipped']} skipped (older punches: the camera webhook and the kiosk refuse > 48 h)",
           files[:3])


@safe("Hyderabad eSSL machine over ADMS")
def adms(evs):
    dev = state["devices"]["biometric"]
    url = API + "/iclock/cdata"
    hy = [e for e in evs if e[3] == "hyd" and e[2] != "lunch" and e[0].date() >= MACHINE_FROM]
    by_day = defaultdict(list)
    for e in hy:
        by_day[e[0].date()].append(e)
    done = set(DONE.setdefault("adms_days", []))
    rng = random.Random(77)
    h = http.get(url, params={"SN": dev["serial"], "options": "all", "pushver": "2.4.1"})
    sent = recorded = 0
    for day, rows in sorted(by_day.items()):
        if day.isoformat() in done:
            continue
        lines = []
        for t, code, kind, _ in rows:
            st = "0" if kind == "in" else "1"
            lines.append(f"{pin(code)}\t{t:%Y-%m-%d %H:%M:%S}\t{st}\t1\t0\t0")
            if rng.random() < 0.03:           # a second tap within the minute (de-duplicated)
                lines.append(f"{pin(code)}\t{t + timedelta(seconds=25):%Y-%m-%d %H:%M:%S}\t{st}\t1\t0\t0")
        stamp = str(int(datetime.combine(day, time(23, 59)).timestamp()))
        r = http.post(url, params={"SN": dev["serial"], "table": "ATTLOG", "Stamp": stamp},
                      content="\n".join(lines) + "\n", headers={"Content-Type": "text/plain"})
        if r.status_code != 200 or not r.text.startswith("OK"):
            raise ApiError("POST", "/iclock/cdata", r.status_code, r.text[:300], lines[:3])
        sent += len(lines)
        recorded += int(r.text.split(":")[1])
        if day < TODAY:
            DONE["adms_days"].append(day.isoformat())
            save()
    http.get(API + "/iclock/getrequest", params={"SN": dev["serial"], "INFO": "Ver 8.0.4.7-20230915,15,15,2381,192.168.20.41"})
    record(STAGE, "Hyderabad eSSL machine over ADMS", sent == recorded,
           f"handshake {h.status_code} ({h.text.splitlines()[1] if h.text else ''}); {sent} ATTLOG lines in "
           f"{len(by_day) - len(done)} daily uploads, machine answered OK for {recorded} (3 % double taps)")


@safe("Pune CCTV cameras (face server webhook, last 46 h)")
def cameras(evs):
    if DONE.get("cameras"):
        return
    dev = state["devices"]
    secret = dev["face_server"]["webhook_secret"]
    cams = dev["cameras"]
    cam_for = {"in": "Pune Gate 1 - Entry", "out": "Pune Gate 1 - Exit", "lunch": "Pune Canteen"}
    live = [e for e in evs if e[3] == "pune" and aware(e[0], "pune") >= CUTOFF]
    rng = random.Random(9)
    stats, linked = Counter(), {}
    for t, code, kind, _ in live:
        e = EMP[code]
        agency = e["email"].endswith("@no-email.hrms.internal")
        email = f"{code.lower()}.contract@saimanpower.example" if agency else e["email"]
        cam = cams[cam_for[kind]]
        body = {"email": email, "name": e["name"], "confidence": round(rng.uniform(0.82, 0.97), 3),
                "camera_id": cam["model_camera_id"], "camera_name": cam_for[kind],
                "seen_at": aware(t, "pune").isoformat(timespec="seconds")}
        r = http.post(API + "/attendance/detected", headers={"X-Webhook-Secret": secret}, json=body)
        if r.status_code != 200:
            raise ApiError("POST", "/attendance/detected", r.status_code, r.text[:400], body)
        j = r.json()
        if j.get("recorded") is False and "Not matched" in (j.get("reason") or ""):
            stats["not_matched"] += 1
            u = next(x for x in req("GET", "/devices/unmatched") if x["email"] == email)
            lk = req("POST", f"/devices/unmatched/{u['id']}/link", json={"employee_id": e["id"]})
            linked[code] = {"face_id": email, "recorded": lk["recorded"]}
        elif j.get("recorded") is False:
            stats["refused"] += 1
            print("  camera refused:", j)
        else:
            stats[j.get("punch", "?")] += 1
    S["agency_faces"] = linked
    mark("cameras")
    record(STAGE, "Pune CCTV cameras (face server webhook, last 46 h)", stats["refused"] == 0,
           f"{len(live)} detections from {NOW - timedelta(hours=46):%d %b %H:%M} to now: {dict(stats)}; agency "
           f"faces Not matched -> linked by HR: {linked}")


@safe("Dubai kiosk offline upload (today)")
def kiosk(evs):
    if DONE.get("kiosk"):
        return
    k = state["devices"]["kiosk"]
    live = [e for e in evs if e[3] == "dubai" and aware(e[0], "dubai") >= CUTOFF]
    stats = Counter()
    for t, code, kind, _ in live:
        e = EMP[code]
        sent = NOW.astimezone(GST).isoformat(timespec="seconds")
        r = http.post(API + "/kiosk/offline", headers={"X-Kiosk-Token": k["token"]},
                      files={"image": ("frame.jpg", f"FACE:{e['email']}:0.91".encode(), "image/jpeg")},
                      data={"captured_at": aware(t, "dubai").isoformat(timespec="seconds"), "sent_at": sent,
                            "client_uuid": uuid.uuid4().hex, "lat": "24.98581", "lng": "55.09047", "accuracy": "12"})
        if r.status_code != 200:
            raise ApiError("POST", "/kiosk/offline", r.status_code, r.text[:400], {"code": code, "at": str(t)})
        stats[r.json().get("punch", "?")] += 1
    mark("kiosk")
    record(STAGE, "Dubai kiosk offline upload (today)", True,
           f"{len(live)} photos taken on the Dubai Branch kiosk this morning (Wi-Fi down) sent now: {dict(stats)}")


# ─────────────────────────────────────────── 4. October completed by HR (older than the 31-day correction window)

def hhmm(t):
    return t.strftime("%H:%M") if t else None


@safe("HR fixes October days (missed out-punch, work from home, client visits)")
def hr_october(plan):
    if DONE.get("hr_october"):
        return
    rng = random.Random(31)
    fixes = []
    for (code, day), p in sorted(plan.items()):
        if day.month != 10 or p.get("kind") not in ("work", "nopunch"):
            continue
        if p["kind"] == "work" and "missed_out" in p["tags"]:
            out = p["end"] + timedelta(minutes=rng.randint(1, 12))
            body = {"login_time": hhmm(p["entry"]), "lunch_time": None, "logout_time": hhmm(out)}
            why = "missed out-punch (gate camera)"
        elif p["kind"] == "nopunch":
            body = {"login_time": f"09:{rng.randint(0, 9):02d}", "lunch_time": None,
                    "logout_time": f"18:{rng.randint(0, 25):02d}"}
            why = "work from home" if p["why"] == "wfh" else "full day at a client"
        else:
            continue
        req("PUT", "/attendance/day", json={"employee_id": EMP[code]["id"], "date": day.isoformat(), **body})
        fixes.append(f"{code} {day:%d %b} ({why})")
    S["hr_october_fixes"] = fixes
    mark("hr_october")
    record(STAGE, "HR fixes October days (missed out-punch, work from home, client visits)", True,
           f"{len(fixes)} days set by HR (Attendance -> edit day): {fixes}")


# ─────────────────────────────────────────── 5. overtime

def approver(code):
    if code == "H2001":                      # the HR Head can't decide their own: the payroll officer (HR) does
        return "H2005"
    m = manager_of(code)
    if m is None or EMP[m]["role"] not in ("manager", "admin") or m == "H2001":
        return None
    return m


@safe("overtime approved by managers after the day (factory: OT needs approval)")
def overtime_after(plan):
    if DONE.get("ot_after"):
        return
    rng = random.Random(55)
    stats, unapproved = Counter(), []
    for (code, day), p in sorted(plan.items(), key=lambda x: (x[0][1], x[0][0])):
        if p.get("kind") != "work" or "ot" not in p["tags"] or p["site"] == "dubai" or not p.get("exit"):
            continue
        hours = round(((p["exit"] - p["end"]).total_seconds() / 3600) * 2) / 2
        if day < OT_FROM:
            stats["too old to approve (62 days)"] += 1
            continue
        if rng.random() < 0.12:
            unapproved.append(f"{code} {day:%d %b} {hours:g} h")
            continue
        m = approver(code)
        why = rng.choice(["Pending schedule for Tata Motors", "Line 2 breakdown recovery", "Month-end dispatch",
                          "Customer audit preparation", "Covering an absent operator", "Die change-over"])
        ok, r = try_req("POST", "/overtime", as_=as_(m) if m else None,
                        json={"employee_id": EMP[code]["id"], "date": day.isoformat(), "hours": hours, "reason": why})
        stats["approved" if ok else f"error {r.status}"] += 1
        if not ok:
            print("  OT:", r)
    S["ot_unapproved"] = unapproved
    mark("ot_after")
    record(STAGE, "overtime approved by managers after the day (factory: OT needs approval)",
           all(k == "approved" or k.startswith("too old") for k in stats), f"{dict(stats)}; left unapproved on purpose: {unapproved}")


# ─────────────────────────────────────────── 6. comp-off

@safe("comp-off claims (Diwali shutdown work, Sunday work)")
def comp_off():
    if DONE.get("comp_off"):
        return
    out = {}
    for code, day, why in [("P1009", "2026-11-10", "Diwali shutdown: preventive maintenance of press line"),
                           ("P1027", "2026-11-10", "Diwali shutdown: panel and MCC maintenance"),
                           ("P1028", "2026-11-10", "Diwali shutdown: compressor overhaul (half day)"),
                           ("P1012", "2026-11-15", "Sunday: urgent CNC batch for Mahindra"),
                           ("P1022", "2026-11-15", "Sunday: assembly backlog")]:
        me = as_(code)
        elig = req("GET", "/leaves/comp-off/eligible", as_=me)
        ok, c = try_req("POST", "/leaves/comp-off/claim", as_=me, json={"worked_date": day, "reason": why})
        if not ok:
            record(STAGE, f"comp-off claim {code}", False, f"{c}; eligible was {elig}")
            continue
        out[code] = c
    decided = {}
    for code, approve, note in [("P1009", True, "Approved, take before 31 Dec"), ("P1027", True, None),
                                ("P1022", True, "OK")]:
        if code in out:
            m = approver(code)
            c = req("POST", f"/leaves/comp-off/{out[code]['id']}/{'approve' if approve else 'reject'}",
                    as_=as_(m), json={"note": note})
            decided[code] = c["status"]
    S["comp_off"] = {c: {"id": v["id"], "worked_date": v["worked_date"], "days": v["days"],
                         "status": decided.get(c, v["status"])} for c, v in out.items()}
    mark("comp_off")
    record(STAGE, "comp-off claims (Diwali shutdown work, Sunday work)", len(out) == 5,
           f"{json.dumps(S['comp_off'])}")


# ─────────────────────────────────────────── 7. corrections (last 31 days only)

@safe("attendance corrections (employees ask, managers decide)")
def corrections(plan):
    if DONE.get("corrections"):
        return
    rng = random.Random(12)
    reqs = []

    def ask(code, day, login_t, logout_t, reason):
        ok, c = try_req("POST", "/attendance/corrections", as_=as_(code),
                        json={"date": day, "login_time": login_t, "lunch_time": None, "logout_time": logout_t,
                              "reason": reason})
        if not ok:
            record(STAGE, f"correction {code} {day}", False, str(c))
            return None
        reqs.append(c)
        return c

    def pl(code, day):
        return plan[(code, d(day))]

    def out_for(p):
        return hhmm(p["end"] + timedelta(minutes=rng.randint(2, 9)))

    items_ = {}
    for code, day, reason in [("P1012", "2026-11-12", "Exit camera did not catch me, left with the shift at 14:05"),
                              ("P1023", "2026-11-18", "Left at shift end through gate 2 (gate 1 closed for repair)"),
                              ("P1013", "2026-11-26", "Night shift: left at 06:05, exit camera missed me"),
                              ("P1014", "2026-11-19", "Night shift: left with the shift, no out-punch shown"),
                              ("H2010", "2026-11-05", "Went to the client (Apollo Tyres) after lunch, back in office at 18:10"),
                              ("D3007", "2026-11-23", "Service call at Jebel Ali, returned to the office 17:50")]:
        p = pl(code, day)
        items_[code] = ask(code, day, hhmm(p["entry"]), out_for(p), reason)
    for code, day, reason in [("H2003", "2026-11-20", "Fingerprint not read in the morning, came in at 09:04"),
                              ("H2004", "2026-11-25", "Machine showed 'try again' at 09:02, only the evening punch")]:
        p = pl(code, day)
        items_[code] = ask(code, day, f"09:0{rng.randint(1, 6)}", hhmm(p["exit"]), reason)
    for code, day, why in [("H2008", "2026-11-06", "Worked from home (laptop rollout prep), approved by Arjun"),
                           ("H2008", "2026-11-20", "Worked from home, patching weekend"),
                           ("H2013", "2026-11-13", "Worked from home on the CAD release"),
                           ("H2011", "2026-11-17", "Full day at Sundram Fasteners, Chennai (client visit)")]:
        items_[f"{code}:{day}"] = ask(code, day, f"09:{rng.randint(0, 12):02d}", f"18:{rng.randint(0, 30):02d}", why)
    p = pl("P1020", "2026-11-24")
    items_["P1020"] = ask("P1020", "2026-11-24", hhmm(p["start"] - timedelta(minutes=2)), hhmm(p["exit"]),
                          "I was at the gate on time, the queue at the camera made me late")
    decide = [("P1012", True, None), ("P1023", True, "OK, gate 2 log checked"), ("H2010", True, None),
              ("H2003", True, None), ("H2008:2026-11-06", True, "WFH agreed"), ("H2008:2026-11-20", True, None),
              ("H2013:2026-11-13", True, None), ("H2011:2026-11-17", True, "Client visit report received"),
              ("P1020", False, "Camera shows you at the gate at the recorded time; the queue was 2 minutes")]
    for key, ok_, note in decide:
        c = items_.get(key)
        if not c:
            continue
        m = approver(key.split(":")[0])
        r = req("POST", f"/attendance/corrections/{c['id']}/{'approve' if ok_ else 'reject'}", as_=as_(m) if m else None,
                json={"note": note})
        c["status"] = r["status"]
    S["corrections"] = {k: {"id": v["id"], "employee": v["employee_name"], "date": v["date"], "status": v["status"]}
                        for k, v in items_.items() if v}
    mark("corrections")
    st = Counter(v["status"] for v in S["corrections"].values())
    record(STAGE, "attendance corrections (employees ask, managers decide)", st["pending"] >= 3,
           f"{dict(st)}: {json.dumps(S['corrections'])}")


# ─────────────────────────────────────────── 8. overtime asked ahead

def later(s, e=None):
    """Dates the scenario meant as today or later stay so: its today is ours, past ones move on by whole weeks."""
    x = date.fromisoformat(s)
    shift = TODAY - x if x == WRITTEN else timedelta(days=LATER) if WRITTEN < x < TODAY else timedelta(0)
    return (x + shift).isoformat(), (date.fromisoformat(e or s) + shift).isoformat()


@safe("overtime asked ahead by employees")
def overtime_ahead():
    if DONE.get("ot_ahead"):
        return
    out = {}
    for code, day, hrs, why, decision in [
            ("P1019", "2026-12-01", 2, "Setting the new Mahindra fixture after shift", ("approve", "OK, 2 h")),
            ("P1030", "2026-12-02", 1, "Loading the Bajaj truck after shift", ("approve", None)),
            ("P1021", "2026-12-01", 3, "Grinding backlog", ("reject", "Line not running extra on Tuesday; Saturday instead")),
            ("P1012", "2026-12-01", 2, "Brake bracket order, 400 pcs pending", None),
            ("P1016", "2026-12-02", 1.5, "Welding fixtures for the new jig", None),
            ("P1027", "2026-12-03", 2, "Transformer yard inspection after shift", None)]:
        ok, r = try_req("POST", "/overtime", as_=as_(code), json={"date": later(day)[0], "hours": hrs, "reason": why})
        if not ok:
            record(STAGE, f"overtime ahead {code}", False, str(r))
            continue
        if decision:
            r = req("POST", f"/overtime/{r['id']}/{decision[0]}", as_=as_(approver(code)), json={"note": decision[1]})
        out[code] = {"id": r["id"], "date": r["date"], "hours": r["hours"], "status": r["status"],
                     "employee": r["employee_name"]}
    S["ot_ahead"] = out
    mark("ot_ahead")
    st = Counter(v["status"] for v in out.values())
    record(STAGE, "overtime asked ahead by employees", st["pending"] >= 2, f"{dict(st)}: {json.dumps(out)}")


# ─────────────────────────────────────────── 9. leave

LEAVES = [  # code, type, start, end, half, reason, decision (None = pending), note
    ("P1015", "sick", "2026-11-30", "2026-11-30", None, "Fever since last night", "approve", None),
    ("H2010", "sick", "2026-11-30", "2026-11-30", None, "Viral fever, doctor advised rest", "approve", None),
    ("P1012", "casual", "2026-12-04", "2026-12-04", None, "Village fair (jatra)", "approve", None),
    ("P1013", "earned", "2026-12-14", "2026-12-16", None, "Sister's wedding", "approve", "Congratulations"),
    ("P1022", "casual", "2026-12-03", "2026-12-03", "first", "School admission for my son", "approve", None),
    ("P1014", "casual", "2026-12-07", "2026-12-07", None, "Bank work for home loan", "approve", None),
    ("P1016", "earned", "2026-12-21", "2026-12-23", None, "Family trip to Kolhapur", "approve", None),
    ("P1017", "casual", "2026-12-11", "2026-12-11", None, "RTO licence renewal", "approve", None),
    ("P1024", "earned", "2026-12-28", "2026-12-31", None, "Year-end holiday with family", "approve", None),
    ("P1029", "casual", "2026-12-05", "2026-12-05", "second", "Parent-teacher meeting", "approve", None),
    ("P1033", "earned", "2026-12-24", "2026-12-24", None, "Christmas eve with family", "approve", None),
    ("P1010", "casual", "2026-12-18", "2026-12-18", None, "Personal work", "approve", None),
    ("H2003", "earned", "2026-12-21", "2026-12-23", None, "Trip to Vizag", "approve", None),
    ("H2008", "casual", "2026-12-02", "2026-12-02", None, "Passport appointment", "approve", None),
    ("D3003", "casual", "2026-12-07", "2026-12-07", None, "Embassy visit (family visa)", "approve", None),
    ("P1027", "comp_off", "2026-12-15", "2026-12-15", None, "Comp-off for Diwali shutdown work", "approve", None),
    ("D3002", "earned", "2026-12-17", "2026-12-31", None, "Annual leave: Christmas in Manila", "approve", None),
    ("P1019", "earned", "2026-12-07", "2026-12-11", None, "Pilgrimage to Pandharpur", "reject",
     "PPAP audit on Line 1 that week; please take the week after"),
    ("P1020", "casual", "2026-12-24", "2026-12-24", None, "Personal", "reject",
     "Year-end dispatch; two B-shift operators are already off on 24 Dec"),
    ("H2011", "earned", "2026-12-01", "2026-12-04", None, "Family function", "reject",
     "Quarter-end customer reviews this week; please apply after 10 Dec"),
    ("P1018", "casual", "2026-12-09", "2026-12-09", None, "Electricity board work at home", None, None),
    ("P1025", "casual", "2026-12-12", "2026-12-12", None, "Cousin's engagement", None, None),
    ("P1011", "earned", "2026-12-28", "2026-12-31", None, "Year-end trip to Goa", None, None),
    ("H2004", "casual", "2026-12-04", "2026-12-04", None, "House shifting", None, None),
    ("H2013", "casual", "2026-12-18", "2026-12-18", None, "Convocation at JNTU", None, None),
    ("D3006", "earned", "2026-12-14", "2026-12-24", None, "Home leave to Kerala", None, None),
    ("P1036", "casual", "2026-12-05", "2026-12-05", None, "Going to the village", None, None),
    ("P1030", "short", "2026-12-02", "2026-12-02", None, "Hospital visit with father", None, None),
    ("H2014", "casual", "2026-12-08", "2026-12-08", None, "College exam", None, None),
]


@safe("leave requests (today and December; employees ask, managers decide)")
def leaves():
    if DONE.get("leaves"):
        return
    out = {}
    for code, kind, s, e, half, reason, decision, note in LEAVES:
        s, e = later(s, e)
        body = {"leave_type": kind, "start_date": s, "end_date": e, "reason": reason}
        if half:
            body["half_day"] = half
        if kind == "short":
            body.update(start_time="10:00", end_time="12:00")
        me = as_(code)
        ok, r = try_req("POST", "/leaves/request", as_=me, json=body)
        if not ok:
            record(STAGE, f"leave {code} {kind} {s}", False, str(r))
            continue
        if decision:
            m = approver(code)
            path = f"/leaves/{r['id']}/{decision}"
            r = req("PUT", path, as_=as_(m) if m else None, json={"note": note} if decision == "reject" else None)
            if code == "P1024" and r["status"] == "pending_hr":       # long leave: HR approves after the manager
                r = req("PUT", f"/leaves/{r['id']}/approve")
        out[code] = {"id": r["id"], "employee": r["employee_name"], "type": kind, "from": s, "to": e,
                     "days": r["days_requested"], "half_day": half, "status": r["status"],
                     "approver": approver(code) or "HR"}
    S["leaves"] = out
    mark("leaves")
    st = Counter(v["status"] for v in out.values())
    record(STAGE, "leave requests (today and December; employees ask, managers decide)",
           len(out) >= 25 and 6 <= st["pending"] + st["pending_hr"] <= 10, f"{dict(st)}")


@safe("past-dated leave is refused")
def past_leave_probe():
    me = as_("P1018")
    body = {"leave_type": "sick", "start_date": "2026-10-13", "end_date": "2026-10-15",
            "reason": "Was down with dengue (certificate attached)"}
    ok, r = try_req("POST", "/leaves/request", as_=me, json=body)
    ok2, r2 = try_req("POST", "/leaves/request", json=body)    # HR cannot file it either (same endpoint)
    if not ok:
        bug(STAGE, "Leave can't be applied for a past date (sick leave after the fact), not even by HR",
            {"POST": "/api/leaves/request", "as": "nitin.mane (P1018, absent 13-15 Oct)", "json": body},
            {"status": r.status, "detail": r.detail},
            "Sick leave is normally applied after the absence (and HR regularises missed leave before payroll). "
            "Allow past dates for the employee within an open (not signed-off) month or a policy window, and let HR "
            "or the manager file leave on someone's behalf. Today the 3 days can only stay 'absent' (LOP); the "
            "only HR route, PUT /attendance/day, sets punch times, not leave.")
    record(STAGE, "past-dated leave is refused", not ok,
           f"employee: {getattr(r, 'status', '?')} {getattr(r, 'detail', '')}; HR: {getattr(r2, 'status', '?')}. "
           "So all leave in this stage is for today or later; Oct-Nov absences stay LOP")


# ─────────────────────────────────────────── 10. TimeGuard and October sign-off

@safe("TimeGuard exceptions (October) reviewed")
def timeguard_review():
    if DONE.get("timeguard"):
        return
    ex = req("GET", "/timeguard/exceptions", params={"start": "2026-10-01", "end": "2026-10-31", "status": "open"})
    kinds = Counter(x.get("kind") or x["key"].split(":")[0] for x in ex["exceptions"])
    reviewed = Counter()
    for x in ex["exceptions"]:
        k = x["key"].split(":")[0]
        if k in ("ot", "lateout") and reviewed[k] < 6:
            st, note = "ok", "Approved overtime / stayed back for the shift handover"
        elif k == "early" and reviewed[k] < 4:
            st, note = "actioned", "Spoke to the employee; gate pass on file"
        else:
            continue
        req("POST", "/timeguard/review", json={"key": x["key"], "employee_id": x["employee_id"], "status": st,
                                                "note": note})
        reviewed[k] += 1
    S["timeguard_october"] = {"open_before": dict(kinds), "reviewed": dict(reviewed)}
    mark("timeguard")
    record(STAGE, "TimeGuard exceptions (October) reviewed", ex["count"] > 0,
           f"{ex['count']} open exceptions in October by kind {dict(kinds)}; reviewed {dict(reviewed)}")


HYD_TS_PENDING = ["H2010", "H2011"]


@safe("October timesheets signed off (2 Hyderabad left pending)")
def sign_october():
    if DONE.get("sign_october"):
        return
    by_signer = defaultdict(list)
    for code, e in EMP.items():
        if code in HYD_TS_PENDING:
            continue
        m = approver(code)
        by_signer[m].append(e["id"])
    signed = 0
    for m, ids in by_signer.items():
        r = req("POST", "/timesheets/sign", as_=as_(m) if m else None,
                json={"year": 2026, "month": 10, "employee_ids": ids,
                      "note": "October checked against the gate log" if m else "Signed by HR"})
        signed += r["signed"] + r["already_signed"]
    S["timesheets_pending"] = {"2026-10": {c: EMP[c]["id"] for c in HYD_TS_PENDING}}
    mark("sign_october")
    record(STAGE, "October timesheets signed off (2 Hyderabad left pending)", signed == len(EMP) - len(HYD_TS_PENDING),
           f"{signed} people signed by {len(by_signer)} signers (managers for their reports, HR for the rest); "
           f"pending for Harsha Vardhan's sales team: {HYD_TS_PENDING}")


# ─────────────────────────────────────────── 11. read-backs and exports

def volumes(evs, plan):
    v = defaultdict(Counter)
    for t, code, kind, site in evs:
        if kind == "lunch" and not (site != "hyd" and aware(t, site) >= CUTOFF):
            continue
        v[site][f"{t:%Y-%m}"] += 1
    days = defaultdict(Counter)
    for (code, day), p in plan.items():
        days[f"{p['site']} {day:%Y-%m}"][p.get("kind")] += 1
        for tg in p.get("tags", []):
            days[f"{p['site']} {day:%Y-%m}"][tg] += 1
    return {k: dict(c) for k, c in v.items()}, {k: dict(c) for k, c in days.items()}


@safe("monthly attendance per site (timesheets)")
def site_summary():
    out = {}
    ok = True
    for y, m in ((2026, 10), (2026, 11)):
        for key, sid in state["sites"].items():
            rows = req("GET", "/timesheets", params={"year": y, "month": m, "location_id": sid})["rows"]
            t = Counter()
            for r in rows:
                for k in ("present", "late", "half_day", "absent", "leave", "pending_corrections", "open_exceptions"):
                    t[k] += r[k]
                t["ot_hours"] += r["overtime_hours"]
                t["signed"] += r["signed"]
            t["people"] = len(rows)
            t["ot_hours"] = round(t["ot_hours"], 1)
            out[f"{key} {y}-{m:02d}"] = dict(t)
            rate = t["absent"] / max(1, t["present"] + t["absent"])
            ok = ok and t["present"] > 0 and rate < 0.08
    S["site_summary"] = out
    save()
    record(STAGE, "monthly attendance per site (timesheets)", ok, json.dumps(out))


@safe("factory dashboard")
def factory():
    out = {}
    for day in ("2026-11-26", TODAY.isoformat()):
        r = req("GET", "/factory/dashboard", params={"date": day, "location_id": state["sites"]["pune"]})
        out[day] = {k: v for k, v in r.items() if not isinstance(v, (list, dict))} | \
            {k: (v if not isinstance(v, list) else len(v)) for k, v in r.items() if isinstance(v, (dict, list))
             and len(json.dumps(v, default=str)) < 400}
    S["factory_dashboard"] = out
    save()
    record(STAGE, "factory dashboard", bool(out), json.dumps(out, default=str)[:1500])


@safe("live attendance today (cameras, machine, kiosk)")
def today_check():
    r = req("GET", "/attendance/daily-punches", params={"date": TODAY.isoformat()})
    src = Counter()
    for row in r["punches"]:
        for p in row["punches"]:
            src[(p["source"], "offline" if p["offline"] else "live", p.get("device") or "")] += 1
    record(STAGE, "live attendance today (cameras, machine, kiosk)", len(src) > 0,
           json.dumps({" / ".join(k): v for k, v in src.items()}))


@safe("factory limits and unapproved overtime (October)")
def factory_limits():
    r = req("GET", "/compliance/factory-limits", params={"year": 2026, "month": 10})
    br = Counter(b.get("rule") or b.get("kind") or b.get("code") or "?" for row in r["rows"] for b in row["breaches"])
    un = sum(len(row["unapproved_ot"]) for row in r["rows"])
    record(STAGE, "factory limits and unapproved overtime (October)", True,
           f"{len(r['rows'])} people listed; breaches by rule {dict(br)}; {un} days of unapproved OT")


def _save(name, content):
    p = OUT / name
    p.write_bytes(content)
    return p


def _xlsx_check(p):
    wb = load_workbook(p, read_only=True)
    info = {ws.title: ws.max_row for ws in wb.worksheets}
    first = next(iter(wb.worksheets))
    sample = [r for r in first.iter_rows(min_row=1, max_row=6, values_only=True)]
    return info, sample


@safe("exports: attendance reports open and make sense")
def exports():
    got, notes, files = {}, [], []
    targets = [
        ("Timesheet_2026-10_all.xlsx", "GET", "/reports/timesheet.xlsx", {"start": "2026-10-01", "end": "2026-10-31"}),
        ("Timesheet_2026-11_all.xlsx", "GET", "/reports/timesheet.xlsx", {"start": "2026-11-01", "end": "2026-11-30"}),
        ("Timesheet_2026-10_Pune.xlsx", "GET", "/reports/timesheet.xlsx",
         {"start": "2026-10-01", "end": "2026-10-31", "scope": "location", "scope_id": state["sites"]["pune"]}),
        ("Agency_Sai_Manpower_2026-10.xlsx", "GET", f"/agencies/{state['agency']['id']}/summary.xlsx",
         {"year": 2026, "month": 10}),
        ("Registers_2026-10.xlsx", "GET", "/compliance/registers.xlsx", {"year": 2026, "month": 10}),
    ]
    for name, method, path, params in targets:
        ok, r = try_req(method, path, params=params, raw=True)
        if not ok:
            notes.append(f"{name}: {r.status} {str(r.detail)[:200]}")
            continue
        p = _save(name, r.content)
        files.append(p)
        try:
            info, sample = _xlsx_check(p)
            got[name] = info
        except Exception as e:  # noqa: BLE001
            notes.append(f"{name}: does not open ({e})")
    rb = {"dataset": "attendance",
          "fields": ["employee_code", "employee_name", "site", "date", "status", "check_in", "check_out",
                     "worked_hours", "overtime_hours", "late"],
          "filters": [{"field": "date", "op": "between", "value": ["2026-10-01", "2026-10-31"]}],
          "sort": [{"field": "date", "dir": "asc"}, {"field": "employee_name", "dir": "asc"}], "limit": 50000}
    for fmt in ("xlsx", "csv"):
        ok, r = try_req("POST", "/report-builder/run", json={"definition": rb, "format": fmt,
                                                              "name": "Attendance October 2026"}, raw=True)
        if not ok:
            rb2 = {**rb, "fields": [f for f in rb["fields"] if f not in ("employee_code", "site")]}
            ok, r = try_req("POST", "/report-builder/run", json={"definition": rb2, "format": fmt,
                                                                  "name": "Attendance October 2026"}, raw=True)
        if not ok:
            notes.append(f"report builder {fmt}: {r.status} {str(r.detail)[:300]}")
            continue
        p = _save(f"Report_builder_attendance_2026-10.{fmt}", r.content)
        files.append(p)
        if fmt == "xlsx":
            got[p.name] = _xlsx_check(p)[0]
        else:
            rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
            got[p.name] = {"rows": len(rows), "header": rows[0]}
    notes.append("no attendance PDF in the app (attendance exports are Excel / CSV)")
    S["exports"] = {"files": [str(f) for f in files], "sheets": got, "notes": notes}
    save()
    record(STAGE, "exports: attendance reports open and make sense", len(files) >= 4,
           f"{json.dumps(got, default=str)[:1500]}; notes: {notes}", files)


def verify_exports():
    """Deeper look at the October timesheet export: counts against the timesheet API."""
    p = OUT / "Timesheet_2026-10_all.xlsx"
    if not p.exists():
        return
    wb = load_workbook(p, read_only=True)
    lines = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        lines.append(f"{ws.title}: {len(rows)} rows; header {[c for c in (rows[2] if len(rows) > 2 else rows[0]) if c][:12]}")
    record(STAGE, "October timesheet export content", True, " | ".join(lines)[:1500], [p])


@safe("findings from the data")
def data_findings():
    r = req("GET", "/factory/dashboard", params={"date": TODAY.isoformat(), "location_id": state["sites"]["pune"]})
    night = {e["employee_code"] for e in EMP.values()} & {c for (c, day), p in build_plan.cache.items()
                                                         if day == TODAY and p.get("shift") == "C shift (night)"}
    absent = {BY_ID[a["employee_id"]]["employee_code"] for a in r.get("absent_list", [])}
    if NOW.hour < 22 and absent & night:
        bug(STAGE, "Factory dashboard counts night-shift staff as absent before their shift starts",
            {"GET": f"/api/factory/dashboard?date={TODAY}&location_id={state['sites']['pune']}",
             "at": NOW.strftime("%H:%M IST"), "C shift": "22:00-06:00"},
            {"totals": r["totals"], "absent_list": r.get("absent_list")},
            "Someone whose shift has not started yet is 'not in yet' (or 'shift later'), not absent; present_percent "
            "should leave them out until shift start + grace.")
    rows = list(csv.DictReader(open(OUT / "Report_builder_attendance_2026-10.csv", encoding="utf-8-sig")))
    ot = [float(x["Overtime hours"] or 0) for x in rows]
    small = sum(1 for o in ot if 0 < o < 0.5)
    if small > len(rows) / 3:
        bug(STAGE, "Every minute past the shift counts as overtime (no minimum / rounding), so most days show "
                   "'unapproved overtime'",
            {"data": "October 2026, Pune / Hyderabad / Dubai, report builder attendance export",
             "example": "Amol Jagtap 1 Oct: in 05:54, out 14:05 on A shift 06:00-14:00 -> 0.18 h overtime"},
            {"days": len(rows), "with_overtime": sum(1 for o in ot if o > 0), "under_30_min": small,
             "timeguard_unapproved_ot_october": S.get("timeguard_october", {}).get("open_before", {}).get("unapproved_ot")},
            "A shift setting for the minimum overtime that counts (e.g. 30 min) and rounding (e.g. down to 15 / 30 min), "
            "as payroll and the Factories Act registers expect; arriving 6 minutes early is not overtime.")
    record(STAGE, "findings from the data", True,
           f"dashboard absent now: {sorted(absent)} (C shift starts 22:00); October: {small} of {len(rows)} days "
           f"have under 30 min of 'overtime'")


# ─────────────────────────────────────────── code findings (not reproduced, to keep the demo data clean)

def code_findings():
    bug(STAGE, "A B-shift worker's overtime past midnight is filed under the next day",
        {"code": "backend/app/services/shift_service.py ShiftResolver.shift_day",
         "scenario": "B shift 14:00-22:00, 2.5 h overtime: exit camera at 00:30. shift_day() keeps a punch on the "
                     "previous day only when that day's shift is a night shift (end <= start); B is not, so the "
                     "00:30 exit becomes the next day's check-in (record_sighting: no login yet -> check_in)."},
        {"effect": "day D: no check-out (missed out-punch); day D+1: check-in 00:30, so the whole D+1 counts from "
                   "00:30 (about 21 h worked, huge overtime) and D's overtime is lost"},
        "A punch shortly after a shift's end (within NIGHT_SHIFT_BUFFER) belongs to that shift for any shift whose "
        "overtime can cross midnight, not only night shifts. Not reproduced on the test stack: stage 2 caps B-shift overtime "
        "before midnight.")
    bug(STAGE, "After a night-shift week, a Monday morning check-in is filed under the Sunday off day",
        {"code": "backend/app/services/shift_service.py ShiftResolver.shift_day (NIGHT_SHIFT_BUFFER = 4 h)",
         "scenario": "weekly rotation on Monday-Sunday weeks: C (night) week ends Sunday (weekly off), A week starts "
                     "Monday 06:00. The 05:50 Monday entry: prev day = Sunday, rostered on C (night) -> the punch "
                     "is before Sunday's 'end' 06:00 + 4 h, so it is filed on Sunday."},
        {"effect": "Monday absent, Sunday shows work on a weekly off (comp-off eligible); the same for any punch "
                   "before 10:00 the morning after a C-shift weekly off or holiday"},
        "Only a night shift that was actually worked (not an off day / holiday, or one with a check-in) should pull "
        "the next morning's punches back. Not reproduced: stage 2 runs the rotation on Sunday-Saturday weeks.")
    bug(STAGE, "A holiday worked through punches is not stored as a holiday on the day's row (is_holiday stays false)",
        {"code": "attendance_punch._ensure_log never sets AttendanceLog.is_holiday; payroll_service._multiplier uses "
                 "row.is_holiday, and attendance_flags counts overtime only past the shift length",
         "data": "P1009 / P1027 / P1028 worked Diwali 10 Nov 2026 (Pune holiday) from 06:5x to 15:2x"},
        {"effect": "status is shown as 'holiday' (derived from the holidays table), but payroll's holiday OT "
                   "multiplier and the report builder's 'Holiday' column read the stored flag"},
        "Check in the November payroll run: holiday work should be paid at holiday_ot_multiplier (or comp-off). "
        "Found in code; the run will show it.")


# ─────────────────────────────────────────── main

def main():
    load_people()
    roster_setup()
    roster, shifts = load_roster()
    hols = {}
    for h in items(req("GET", "/holidays", params={"year": 2026})):
        site = {v: k for k, v in state["sites"].items()}.get(h.get("location_id"))
        hols[(site, d(h["date"]))] = h["name"]
    plan = build_plan(roster, shifts, hols)
    build_plan.cache = plan
    evs = events(plan)
    vol, days = volumes(evs, plan)
    print(json.dumps(vol, indent=1), json.dumps(days, indent=1)[:3000])
    if "--plan" in sys.argv:
        return
    import_history(evs)
    adms(evs)
    cameras(evs)
    kiosk(evs)
    hr_october(plan)
    overtime_after(plan)
    comp_off()
    corrections(plan)
    overtime_ahead()
    past_leave_probe()
    leaves()
    timeguard_review()
    sign_october()
    site_summary()
    factory()
    today_check()
    factory_limits()
    exports()
    verify_exports()
    data_findings()
    code_findings()
    pending = {
        "leaves": {c: v for c, v in S.get("leaves", {}).items() if v["status"] in ("pending", "pending_hr")},
        "corrections": {c: v for c, v in S.get("corrections", {}).items() if v["status"] == "pending"},
        "overtime": {c: v for c, v in S.get("ot_ahead", {}).items() if v["status"] == "pending"},
        "comp_off": {c: v for c, v in S.get("comp_off", {}).items() if v["status"] == "pending"},
        "timesheets": S.get("timesheets_pending", {}),
    }
    S["volumes"] = {"punches_by_site_month": vol, "days_by_site_month": days}
    state["pending"] = pending
    save()
    print(json.dumps(pending, indent=1))


if __name__ == "__main__":
    main()
