"""
Stage 2b: attendance for the second company, Nexora IT (Bengaluru Office, General (Nexora) 10:00-19:00, Sat-Sun off),
1 Oct - 30 Nov 2026, through the HTTP API only. Same rules as stage 2 (stage2_attendance.py).

Run from backend/:  .venv/Scripts/python -m scripts.demo_company.stage2b_nexora

The office has no device: people punch on the web (POST /face/checkin, selfie + GPS against the geofence).
That path only takes today's punches (an offline punch up to 48 h old), so the older history goes in as a punch
export (POST /devices/biometric/import). The app has no work-from-home day type: a WFH day is a web punch from
home (flagged outside the geofence) today, a correction request in the last 31 days, or an HR day edit before that.
"""
from __future__ import annotations

import csv
import io
import json
import random
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

import httpx
from openpyxl import load_workbook

from .common import ADMIN, API, PASSWORD, ApiError, _tokens, bug, folder, items, load_state, login, record, req, \
    save_state, try_req
from .stage2_attendance import IST, NOW, START, TODAY, _xlsx_check, hhmm, later

STAGE = "stage2b"
CUTOFF = NOW - timedelta(hours=46)
OFFICE = (12.95935, 77.69752)
HOME = {"N4005": (12.9116, 77.6446), "N4007": (12.9352, 77.6245)}     # WFH today / Koramangala
OUT = folder("attendance")
http = httpx.Client(timeout=600)
state = load_state()
IT = state["it_company"]
P = state.setdefault("stage2b", {})
DONE = P.setdefault("done", {})
EMP: dict[str, dict] = {}
BY_ID: dict[int, dict] = {}


def save(**top):
    disk = load_state()
    disk["stage2b"] = P
    disk["logins"] = {**disk.get("logins", {}), **state.get("logins", {})}
    disk["employees"] = {**disk.get("employees", {}), **{c: e["id"] for c, e in EMP.items()}}
    for k, v in top.items():
        disk[k] = v(disk.get(k)) if callable(v) else v
    save_state(disk)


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


def load_people():
    for e in req("GET", "/employees"):
        BY_ID[e["id"]] = e
        if (e.get("employee_code") or "").startswith("N") and e["location_id"] == IT["site"]:
            EMP[e["employee_code"]] = e
    save()


_sheet = None


def who(code):
    """(login, password); the first sign-in replaces the temporary password with the common one."""
    global _sheet
    email = EMP[code]["email"]
    try:
        login(email, PASSWORD)
        return email, PASSWORD
    except ApiError:
        pass
    if _sheet is None:
        wb = load_workbook(folder("accounts") / "login_sheet_it_company.xlsx", read_only=True)
        _sheet = {r[0]: (r[2], r[3]) for r in wb.active.iter_rows(min_row=4, values_only=True) if r and r[0]}
    login_id, temp = _sheet[code]
    tok = login(login_id, temp, fresh=True)
    r = req("POST", "/auth/change-password", token=tok, json={"current_password": temp, "new_password": PASSWORD})
    _tokens[login_id] = (r["access_token"], PASSWORD)
    state.setdefault("logins", {})[code] = {
        "login": login_id, "name": EMP[code]["name"], "role": EMP[code]["designation"],
        "note": "first sign-in in stage 2b: temporary password changed to the common one"}
    save()
    return login_id, PASSWORD


def manager_of(code):
    m = BY_ID.get(EMP[code].get("reporting_manager_id"))
    return m["employee_code"] if m else None


# ─────────────────────────────────────────── the plan

FORCE = {("N4008", TODAY): "absent"}           # sick leave today
WFH_PEOPLE = {"N4002": 0.06, "N4003": 0.1, "N4004": 0.1, "N4005": 0.12, "N4007": 0.1, "N4008": 0.08}


def build_plan(holidays):
    rng = random.Random(4001)
    plan = {}
    for code in sorted(EMP):
        joined = date.fromisoformat(EMP[code]["join_date"][:10])
        day = START
        while day <= TODAY:
            d, day = day, day + timedelta(days=1)
            p = plan[(code, d)] = {}
            if d < joined or d.weekday() >= 5:
                p["kind"] = "off"
                continue
            if d in holidays:
                p["kind"] = "holiday"
                continue
            if FORCE.get((code, d)) == "absent" or (d != TODAY and rng.random() < 0.008):
                p["kind"] = "absent"
                continue
            if d != TODAY and rng.random() < WFH_PEOPLE.get(code, 0.02):
                p["kind"] = "wfh"
                p["in"] = datetime.combine(d, time(9, 30)) + timedelta(minutes=rng.randint(0, 40))
                p["out"] = p["in"] + timedelta(hours=9, minutes=rng.randint(0, 50))
                continue
            r = rng.random()
            start = datetime.combine(d, time(9, 30)) + timedelta(
                minutes=rng.randint(0, 45) if r < 0.72 else rng.randint(46, 90))        # 9:30-10:15, some to 11:00
            if code == "N4009":                                                       # HR / ops keeps office hours
                start = datetime.combine(d, time(9, 40)) + timedelta(minutes=rng.randint(0, 25))
            tags = []
            r = rng.random()
            if r < 0.06 and code not in ("N4009", "N4010"):
                end = datetime.combine(d, time(21, 30)) + timedelta(minutes=rng.randint(0, 90))   # release night
                tags.append("late_night")
            elif r < 0.09:
                end = start + timedelta(hours=rng.randint(5, 7), minutes=rng.randint(0, 50))      # left early
                tags.append("early")
            else:
                end = start + timedelta(hours=9, minutes=rng.randint(0, 55))
            start += timedelta(seconds=rng.randint(0, 59))
            end += timedelta(seconds=rng.randint(0, 59))
            if d != TODAY and rng.random() < 0.02:
                end = None
                tags.append("missed_out")
            p.update(kind="work", **{"in": start, "out": end}, tags=tags)
    return plan


# ─────────────────────────────────────────── punches

def csv_text(rows, user_col):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([user_col, "DateTime", "Direction"])
    for t, uid, kind in rows:
        w.writerow([uid, t.strftime("%Y-%m-%d %H:%M:%S"), kind])
    return buf.getvalue()


def upload(name, text):
    tok = login(*ADMIN)
    r = http.post(API + "/devices/biometric/import", headers={"Authorization": f"Bearer {tok}"},
                  files={"file": (name, text.encode(), "text/csv")})
    if r.status_code != 200:
        raise ApiError("POST", "/devices/biometric/import", r.status_code, r.text[:400], name)
    return r.json()


@safe("Nexora punch history (punch export import)")
def history(plan):
    old = sorted((p[k], code, k) for (code, d), p in plan.items() if p.get("kind") == "work"
                 for k in ("in", "out") if p.get(k) and p[k].replace(tzinfo=IST) < CUTOFF)
    files_dir = folder("attendance/punch_files")
    if not DONE.get("employee_code_probe"):
        first = old[0]
        body = csv_text([(first[0], first[1], first[2])], "Employee Code")
        j = upload("nexora_probe_employee_code.csv", body)
        P["probe"] = j
        if j["recorded"] == 0:
            bug(STAGE, "Punch import accepts an 'Employee Code' column but looks it up as a device user ID",
                {"POST": "/api/devices/biometric/import", "file": body.strip().splitlines(),
                 "note": "Nexora people have an employee code but no device user ID (no machine in the office)"},
                j, "A column headed 'Employee Code' (one of the headers parse_csv accepts) should match "
                   "employees.employee_code, or fall back to it when no device user ID matches; today the row "
                   "is skipped with 'No employee has device user ID N4002'.")
            old_ = old
        else:
            old_ = old[1:]
        for code, e in EMP.items():                    # the weekly files carry device user IDs
            if not e.get("device_user_id"):
                req("PUT", f"/employees/{e['id']}", json={"device_user_id": code[1:]})
                e["device_user_id"] = code[1:]
        P["device_ids_set"] = {c: e["device_user_id"] for c, e in EMP.items()}
        DONE["employee_code_probe"] = True
        P["history_rows"] = old_
        save()
    rows = [(t if isinstance(t, datetime) else datetime.fromisoformat(t), c, k)
            for t, c, k in P.get("history_rows", old)]
    weeks = defaultdict(list)
    for t, code, kind in rows:
        weeks[(t.date() - date(2026, 9, 27)).days // 7].append((t, EMP[code].get("device_user_id") or code[1:], kind))
    done = DONE.setdefault("weeks", [])
    st, files = Counter(), []
    for wk, rs in sorted(weeks.items()):
        name = f"nexora_week{wk:02d}_{date(2026, 9, 27) + timedelta(days=7 * wk)}.csv"
        files.append(files_dir / name)
        if name in done:
            continue
        text = csv_text(rs, "User ID")
        (files_dir / name).write_text(text, encoding="utf-8")
        j = upload(name, text)
        st["rows"] += j["rows"]
        st["recorded"] += j["recorded"]
        st["skipped"] += len(j["skipped"])
        print(f"  {name}: {j['rows']} rows, {j['recorded']} recorded {j['skipped'][:3]}")
        done.append(name)
        save()
    P["history_rows"] = []
    save()
    record(STAGE, "Nexora punch history (punch export import)", st["skipped"] == 0,
           f"{len(files)} weekly files; this run {dict(st)}; probe with an 'Employee Code' column: "
           f"{P.get('probe', {}).get('recorded')} recorded ({(P.get('probe', {}).get('skipped') or [''])[0]})",
           files[:2])


def selfie(code, kind, at=None, where=OFFICE):
    data = {"kind": kind, "lat": str(where[0] + random.uniform(-0.0003, 0.0003)),
            "lng": str(where[1] + random.uniform(-0.0003, 0.0003)), "accuracy": "15",
            "device_id": "web-chrome", "client_uuid": uuid.uuid4().hex}
    if at is not None:
        data.update(captured_at=at.replace(tzinfo=IST).isoformat(timespec="seconds"),
                    sent_at=NOW.isoformat(timespec="seconds"))
    return req("POST", "/face/checkin", as_=who(code), data=data,
               files={"image": ("selfie.jpg", f"FACE:{EMP[code]['email']}:0.93".encode(), "image/jpeg")})


@safe("Nexora web punches today (selfie + GPS geofence)")
def today(plan):
    if DONE.get("today"):
        return
    now = NOW.replace(tzinfo=None)
    out, live_out = Counter(), None
    for code in sorted(EMP):
        p = plan[(code, TODAY)]
        if p.get("kind") != "work" or p["in"] >= now - timedelta(minutes=1):   # not in yet
            continue
        home = HOME.get(code) if code == "N4005" else None
        r = selfie(code, "in", p["in"], home or OFFICE)
        out["in flagged" if r["record"]["flagged"] else "in"] += 1
        if home:
            P["wfh_today"] = {"code": code, "flag": r["record"]["flag_reason"], "distance_m": r["record"]["distance_m"]}
        if p["out"] and p["out"] < now - timedelta(minutes=1):
            selfie(code, "out", p["out"], home or OFFICE)
            out["out"] += 1
        elif live_out is None and code != "N4005" and now.hour >= 17:
            r = selfie(code, "out")                               # leaving right now
            live_out = f"{code} {r['record']['time']}"
            out["out now"] += 1
    P["today"] = dict(out)
    DONE["today"] = True
    save()
    record(STAGE, "Nexora web punches today (selfie + GPS geofence)", out["in"] > 0,
           f"{dict(out)} (morning punches queued on the punch page, sent now; {live_out} punched out live); "
           f"WFH today: {P.get('wfh_today')}")


# ─────────────────────────────────────────── WFH days, missed punches

@safe("Nexora WFH and missed punches: HR edits (Oct), corrections (Nov)")
def fixes(plan):
    if DONE.get("fixes"):
        return
    oct_edits, corr = [], Counter()
    window_start = TODAY - timedelta(days=31)
    for (code, d), p in sorted(plan.items(), key=lambda x: (x[0][1], x[0][0])):
        if d >= TODAY:
            continue
        if p.get("kind") == "wfh":
            times, why = (hhmm(p["in"]), hhmm(p["out"])), "Worked from home"
        elif p.get("kind") == "work" and "missed_out" in p["tags"]:
            times = (hhmm(p["in"]), hhmm(p["in"] + timedelta(hours=9, minutes=10)))
            why = "Forgot to punch out on the punch page"
        else:
            continue
        if d < window_start:
            req("PUT", "/attendance/day", json={"employee_id": EMP[code]["id"], "date": d.isoformat(),
                                                "login_time": times[0], "lunch_time": None, "logout_time": times[1]})
            oct_edits.append(f"{code} {d:%d %b} ({why})")
            continue
        c = req("POST", "/attendance/corrections", as_=who(code),
                json={"date": d.isoformat(), "login_time": times[0], "lunch_time": None, "logout_time": times[1],
                      "reason": why + (" (VPN log available)" if why.startswith("Worked") else "")})
        m = manager_of(code)
        r = req("POST", f"/attendance/corrections/{c['id']}/approve", as_=who(m) if m else None,
                json={"note": "WFH agreed" if why.startswith("Worked") else None})
        corr[r["status"]] += 1
    P["fixes"] = {"hr_edits_october": oct_edits, "corrections_november": dict(corr)}
    DONE["fixes"] = True
    save()
    bug(STAGE, "No work-from-home day type: a WFH day is either absent or a hand-edited office day",
        {"company": "Nexora IT (software office)", "routes tried": ["leave types: sick/casual/earned/comp_off/short",
                                                                    "attendance statuses", "corrections"]},
        {"result": f"{len(oct_edits)} October days set by HR with PUT /attendance/day and {sum(corr.values())} "
                   "November correction requests, all shown as plain 'present' with office times; today's WFH "
                   "punch is flagged 'outside the geofence'"},
        "An IT company needs WFH (or 'on duty / remote') as a day type or request: approved by the manager, counted "
        "as present for pay, reported separately, and a home punch not flagged as a geofence breach.")
    record(STAGE, "Nexora WFH and missed punches: HR edits (Oct), corrections (Nov)", True,
           f"HR edits: {oct_edits}; November corrections (approved by Sneha Iyer / Aditya Rao): {dict(corr)}")


# ─────────────────────────────────────────── leave and October sign-off

LEAVES = [("N4008", "sick", "2026-11-30", "2026-11-30", "Migraine, resting at home", "approve"),
          ("N4003", "casual", "2026-12-04", "2026-12-04", "Moving to a new flat", "approve"),
          ("N4006", "earned", "2026-12-21", "2026-12-23", "Family trip to Coorg", "approve"),
          ("N4004", "casual", "2026-12-11", "2026-12-11", "Sister's graduation", None),
          ("N4007", "earned", "2026-12-24", "2026-12-24", "Christmas eve", None)]


@safe("Nexora leave requests")
def leaves():
    if DONE.get("leaves"):
        return
    out = {}
    for code, kind, s, e, why, decision in LEAVES:
        s, e = later(s, e)
        r = req("POST", "/leaves/request", as_=who(code), json={"leave_type": kind, "start_date": s, "end_date": e,
                                                               "reason": why})
        if decision:
            m = manager_of(code)
            r = req("PUT", f"/leaves/{r['id']}/{decision}", as_=who(m) if m else None)
        out[code] = {"id": r["id"], "employee": r["employee_name"], "type": kind, "from": s, "to": e,
                     "days": r["days_requested"], "status": r["status"], "approver": manager_of(code) or "HR"}
    P["leaves"] = out
    DONE["leaves"] = True
    save()
    st = Counter(v["status"] for v in out.values())
    record(STAGE, "Nexora leave requests", st["approved"] == 3 and st["pending"] == 2, f"{dict(st)}: {json.dumps(out)}")


TS_PENDING = "N4005"


@safe("Nexora October timesheets signed (1 left pending)")
def sign():
    if DONE.get("sign"):
        return
    groups = defaultdict(list)
    for code, e in EMP.items():
        if code != TS_PENDING:
            groups[manager_of(code)].append(e["id"])
    n = 0
    for m, ids in groups.items():
        r = req("POST", "/timesheets/sign", as_=who(m) if m else None,
                json={"year": 2026, "month": 10, "employee_ids": ids, "note": "October checked" if m else "Signed by HR"})
        n += r["signed"] + r["already_signed"]
    DONE["sign"] = True
    save()
    record(STAGE, "Nexora October timesheets signed (1 left pending)", n == len(EMP) - 1,
           f"{n} signed: Sneha Iyer (N4002) her team, Aditya Rao (N4001) his, HR for Aditya; pending {TS_PENDING} "
           f"({EMP[TS_PENDING]['name']}, Sneha's report)")


# ─────────────────────────────────────────── read-back and export

@safe("Nexora October / November summary (Bengaluru Office)")
def summary(plan):
    out = {}
    for m in (10, 11):
        rows = req("GET", "/timesheets", params={"year": 2026, "month": m, "location_id": IT["site"]})["rows"]
        t = Counter()
        for r in rows:
            for k in ("present", "late", "half_day", "absent", "leave", "pending_corrections", "open_exceptions"):
                t[k] += r[k]
            t["ot_hours"] += r["overtime_hours"]
            t["signed"] += r["signed"]
        t["people"], t["ot_hours"] = len(rows), round(t["ot_hours"], 1)
        out[f"2026-{m:02d}"] = dict(t)
    exp = Counter(p.get("kind") for (c, d), p in plan.items() if d.month == 10)
    P["summary"] = out
    save()
    o = out["2026-10"]
    ok = o["people"] == 10 and o["present"] == exp["work"] + exp["wfh"] and o["absent"] == exp["absent"]
    record(STAGE, "Nexora October / November summary (Bengaluru Office)", ok,
           f"{json.dumps(out)}; planned October: {dict(exp)}")


@safe("Nexora timesheet export")
def export():
    files, info = [], {}
    for m, last in ((10, 31), (11, 30)):
        r = req("GET", "/reports/timesheet.xlsx", raw=True, params={
            "start": f"2026-{m:02d}-01", "end": f"2026-{m:02d}-{last}", "scope": "location", "scope_id": IT["site"]})
        p = OUT / f"Timesheet_2026-{m:02d}_Nexora_Bengaluru.xlsx"
        p.write_bytes(r.content)
        files.append(p)
        info[p.name] = _xlsx_check(p)[0]
    names = {row[0] for row in load_workbook(files[0], read_only=True)["Summary"].iter_rows(values_only=True) if row}
    ok = all(e["name"] in names for e in EMP.values()) and "Rajesh Kulkarni" not in names
    record(STAGE, "Nexora timesheet export", ok, f"{info}; all 10 Nexora people listed: "
           f"{all(e['name'] in names for e in EMP.values())}", files)


def volumes(plan):
    v = Counter()
    for (code, d), p in plan.items():
        if p.get("kind") == "work":
            v[f"{d:%Y-%m}"] += sum(1 for k in ("in", "out") if p.get(k) and p[k] < NOW.replace(tzinfo=None))
    return dict(v)


def main():
    load_people()
    hols = {date.fromisoformat(h["date"]) for h in items(req("GET", "/holidays", params={"year": 2026}))
            if h.get("location_id") == IT["site"]}
    plan = build_plan(hols)
    days = Counter((f"{d:%Y-%m}", p.get("kind")) for (c, d), p in plan.items())
    print(volumes(plan), sorted(days.items()))
    history(plan)
    today(plan)
    fixes(plan)
    leaves()
    sign()
    summary(plan)
    export()
    P["volumes"] = {"punches_by_month": volumes(plan), "days": {f"{k[0]} {k[1]}": n for k, n in days.items()}}

    def merge_pending(cur):
        cur = dict(cur or {})
        cur["leaves"] = {**cur.get("leaves", {}), **{c: v for c, v in P.get("leaves", {}).items()
                                                     if v["status"] in ("pending", "pending_hr")}}
        ts = dict(cur.get("timesheets", {}))
        ts["2026-10"] = {**ts.get("2026-10", {}), TS_PENDING: EMP[TS_PENDING]["id"]}
        cur["timesheets"] = ts
        return cur
    save(pending=merge_pending)
    print(json.dumps(load_state()["pending"]["leaves"], indent=0)[-600:])


if __name__ == "__main__":
    main()
