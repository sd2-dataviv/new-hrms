"""
Load-test measurements (go-live Stage 2), against a stack filled by scripts/load_seed.py.

Parts (--part, comma-separated; default all):
  api      the main screens' API calls as HR, a manager with 30 reports and an employee:
           1 warm-up + --runs timed runs each, median and p95 (with 5 runs p95 ~ the slowest)
  payroll  POST /payroll/run for a month (default: last month) for everyone, polled until done;
           then one site only. Counts ok / warned / failed and the commonest failure / warning reasons
  rush     the morning camera rush: --rush-people people seen by an entry camera through the face
           model's webhook (POST /attendance/detected), arrivals spread over --rush-seconds, at most 10
           requests at a time; then the same as a burst (all at once, 10 at a time)
  report   report builder: a 6-month attendance export (all people) as xlsx (the 50,000-row cap), and
           the "Payroll cost by department" template (needs the payroll part first)
  import   a bulk-import dry run (check only) of 2,000 employees (1,500 new, 500 changes)

Run from backend/ with the host venv (httpx, openpyxl):
    docker cp hrms-load-backend-1:/app/scripts/load_seed_out.json scripts/load_seed_out.json
    .venv/Scripts/python scripts/load_measure.py --base http://localhost:8051 --label before \
        --part api,payroll,rush,report,import --out ../load_before.json
Webhook secret: the e2e stack's ATTENDANCE_WEBHOOK_SECRET (e2e-webhook-secret), or --webhook-secret.
Only for a disposable test stack: the rush checks people in today and the payroll part writes drafts.
"""
import argparse
import asyncio
import collections
import csv
import io
import json
import os
import re
import statistics
import sys
import time
from datetime import date, timedelta

import httpx

TARGETS = {"dashboard": 1.0, "inbox": 1.0}
DEFAULT_TARGET = 2.0


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100 * len(s) + 0.5)) - 1))
    return s[k]


def get(client, path, **kw):
    """A GET that survives the server closing an idle keep-alive connection (uvicorn: after 5 s)."""
    for attempt in range(3):
        try:
            return client.get(path, **kw)
        except (httpx.RemoteProtocolError, httpx.ConnectError, httpx.ReadError):
            if attempt == 2:
                raise
            time.sleep(1)


def login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    d = r.json()
    if "access_token" not in d:
        sys.exit(f"Login for {email} needs more than a password (MFA?): {list(d)}")
    return {"Authorization": f"Bearer {d['access_token']}"}


def last_month(today):
    first = today.replace(day=1) - timedelta(days=1)
    return first.year, first.month


# ─────────────────────────────────────────────────────────────── api

def api_cases(seed, today):
    y, m = last_month(today)
    busy = seed.get("busiest_day") or (today - timedelta(days=3)).isoformat()
    # a full Monday-Sunday week of last month
    d = date(y, m, 15)
    wk0 = d - timedelta(days=d.weekday())
    wk1 = wk0 + timedelta(days=6)
    emp, mgr = seed["employee"]["id"], seed["manager30"]["id"]
    s, e = seed["start"], (date(y, m, 1).replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    att_preview = {"definition": {"dataset": "attendance",
                                  "fields": ["employee_name", "employee_code", "department", "site", "date", "status",
                                             "check_in", "check_out", "worked_hours", "overtime_hours"],
                                  "filters": [{"field": "date", "op": "between", "value": [s, e.isoformat()]}]}}
    late_tpl = {"definition": {"dataset": "attendance",
                               "filters": [{"field": "date", "op": "relative", "value": "last_month"},
                                           {"field": "late", "is": True, "op": "is", "value": True}],
                               "group_by": [{"field": "department"}],
                               "aggregates": [{"fn": "count"}, {"fn": "count_distinct", "field": "employee_id"}],
                               "sort": [{"field": "count", "dir": "desc"}]}}
    late_tpl["definition"]["filters"][1].pop("is")
    # (name, who, method, path, body, target group)
    return [
        ("HR dashboard: analytics/dashboard", "hr", "GET", "/api/analytics/dashboard", None, "dashboard"),
        ("HR dashboard: analytics/productivity", "hr", "GET", "/api/analytics/productivity", None, "dashboard"),
        ("Employee dashboard: employees/{me}", "emp", "GET", f"/api/employees/{emp}", None, "dashboard"),
        ("Employee dashboard: analytics/me/summary", "emp", "GET", "/api/analytics/me/summary", None, "dashboard"),
        ("Employee dashboard: analytics/me/trend", "emp", "GET", "/api/analytics/me/trend?months=6", None, "dashboard"),
        ("Manager dashboard: team/summary", "mgr", "GET", "/api/team/summary", None, "dashboard"),
        ("Manager dashboard: analytics/me/summary", "mgr", "GET", "/api/analytics/me/summary", None, "dashboard"),
        ("Employees list (all, page loads it whole)", "hr", "GET", "/api/employees", None, None),
        ("Search (top bar) 'kumar'", "hr", "GET", "/api/search?q=kumar", None, None),
        ("Attendance day view: today", "hr", "GET", f"/api/attendance/daily-punches?date={today.isoformat()}", None, None),
        ("Attendance day view: busiest day", "hr", "GET", f"/api/attendance/daily-punches?date={busy}", None, None),
        ("Attendance monthly report, one person", "hr", "GET", f"/api/attendance/monthly-report/{emp}?month={m}&year={y}",
         None, None),
        ("Inbox: HR", "hr", "GET", "/api/inbox", None, "inbox"),
        ("Inbox count: HR (sidebar)", "hr", "GET", "/api/inbox/count", None, "inbox"),
        ("Inbox: manager (30 reports)", "mgr", "GET", "/api/inbox", None, "inbox"),
        ("Inbox: employee", "emp", "GET", "/api/inbox", None, "inbox"),
        ("Payroll: runs list", "hr", "GET", "/api/payroll/runs", None, None),
        ("Timesheets month view: HR (everyone)", "hr", "GET", f"/api/timesheets?year={y}&month={m}", None, None),
        ("Timesheets month view: manager", "mgr", "GET", f"/api/timesheets?year={y}&month={m}", None, None),
        ("TimeGuard exceptions, one week: HR", "hr", "GET",
         f"/api/timeguard/exceptions?start={wk0}&end={wk1}&status=open", None, None),
        ("Leave pending: HR", "hr", "GET", "/api/leaves/pending", None, None),
        ("Leave pending: manager", "mgr", "GET", "/api/team/leaves/pending", None, None),
        ("Directory", "emp", "GET", "/api/directory", None, None),
        ("Org chart", "hr", "GET", "/api/org-chart", None, None),
        ("Report builder preview: 6-month attendance", "hr", "POST", "/api/report-builder/preview", att_preview, None),
        ("Report builder preview: late by department", "hr", "POST", "/api/report-builder/preview", late_tpl, None),
    ]


def run_api(client, heads, seed, runs, today):
    out = []
    for name, who, method, path, body, group in api_cases(seed, today):
        times, status, size = [], None, 0
        n = runs + 1
        i = 0
        while i < n:
            t = time.perf_counter()
            r = (get(client, path, headers=heads[who], timeout=1800) if method == "GET"
             else client.request(method, path, headers=heads[who], json=body, timeout=1800))
            dt = time.perf_counter() - t
            status, size = r.status_code, len(r.content)
            if i:                     # the first call warms caches up and is not counted
                times.append(dt)
            elif dt > 20:             # very slow: one timed run is enough to show it
                n = 2
            i += 1
        target = TARGETS.get(group, DEFAULT_TARGET)
        row = {"name": name, "status": status, "bytes": size, "runs": len(times), "median": statistics.median(times),
               "p95": pct(times, 95), "max": max(times), "target": target}
        row["pass"] = status < 400 and row["p95"] < target
        out.append(row)
        print(f"  {name:55s} {status} {size / 1024:8.0f} KB  median {row['median']:6.2f}s  p95 {row['p95']:6.2f}s"
              f"  target {target:.0f}s  {'PASS' if row['pass'] else 'FAIL'}" + (f" ({len(times)} run)" if len(times) < runs else ""),
              flush=True)
    return out


# ─────────────────────────────────────────────────────────────── payroll

def reasons(results):
    fails, warns = collections.Counter(), collections.Counter()
    for r in results:
        if r.get("status") == "failed":
            fails[re.sub(r"\d+", "#", (r.get("error") or "")[:90])] += 1
        for w in r.get("warnings") or []:
            warns[re.sub(r"[:(].*", "", w)[:80]] += 1
    return fails.most_common(6), warns.most_common(8)


def run_payroll(client, hr, body, label):
    t0 = time.perf_counter()
    if body.get("run_id"):                    # attach to a run already going (started by an earlier attempt)
        run_id = body["run_id"]
    else:
        r = client.post("/api/payroll/run", headers=hr, json=body)
        if r.status_code >= 400:
            return {"label": label, "error": f"{r.status_code} {r.text[:200]}"}
        run_id = r.json()["id"]
    timeline, slow_polls = [], []
    while True:
        time.sleep(3)
        t = time.perf_counter()
        runs = get(client, "/api/payroll/runs", headers=hr, timeout=120).json()
        slow_polls.append(time.perf_counter() - t)
        cur = next(x for x in runs if x["id"] == run_id)
        timeline.append((round(time.perf_counter() - t0), cur["done"], cur["total"]))
        if cur["status"] != "running":
            break
        if time.perf_counter() - t0 > 3600:
            return {"label": label, "error": "still running after an hour", "timeline": timeline}
    total_s = time.perf_counter() - t0
    if cur.get("started_at") and cur.get("finished_at"):      # the server's own clock: the whole run
        from datetime import datetime as _dt
        total_s = (_dt.fromisoformat(cur["finished_at"]) - _dt.fromisoformat(cur["started_at"])).total_seconds()
    t = time.perf_counter()
    detail = get(client, f"/api/payroll/runs/{run_id}", headers=hr, timeout=300)
    detail_s = time.perf_counter() - t
    d = detail.json()
    fails, warns = reasons(d.get("results") or [])
    out = {"label": label, "run_id": run_id, "status": d["status"], "error": d.get("error"), "total": d["total"],
           "ok": d["ok"], "warned": d["warned"], "failed": d["failed"], "locked": d["locked"],
           "seconds": round(total_s, 1), "per_person_ms": round(1000 * total_s / max(1, d["total"]), 1),
           "run_detail_s": round(detail_s, 2), "run_detail_kb": round(len(detail.content) / 1024),
           "poll_list_max_s": round(max(slow_polls), 2), "top_failures": fails, "top_warnings": warns,
           "timeline": timeline[:: max(1, len(timeline) // 12)]}
    print(f"  payroll {label}: {out['total']} people in {out['seconds']}s ({out['per_person_ms']} ms each): "
          f"ok {out['ok']}, warned {out['warned']}, failed {out['failed']}, locked {out['locked']}; "
          f"run detail {out['run_detail_s']}s ({out['run_detail_kb']} KB)", flush=True)
    for f, n in fails:
        print(f"    failed x{n}: {f}")
    for w, n in warns:
        print(f"    warning x{n}: {w}")
    return out


# ─────────────────────────────────────────────────────────────── rush

async def _rush(base, secret, emails, camera, spread_s, concurrency=10):
    sem = asyncio.Semaphore(concurrency)
    lat, errors, codes = [], [], collections.Counter()
    async with httpx.AsyncClient(base_url=base, timeout=60) as c:
        t0 = time.perf_counter()

        async def one(i, email):
            if spread_s:
                await asyncio.sleep(max(0.0, t0 + i * spread_s / len(emails) - time.perf_counter()))
            async with sem:
                t = time.perf_counter()
                try:
                    r = await c.post("/api/attendance/detected", headers={"X-Webhook-Secret": secret},
                                     json={"email": email, "camera_id": camera, "confidence": 0.93})
                    codes[r.status_code] += 1
                    ok = r.status_code == 200 and r.json().get("recorded", True) is not False
                    if not ok:
                        errors.append(f"{r.status_code} {r.text[:120]}")
                except Exception as x:  # noqa: BLE001
                    codes["exception"] += 1
                    errors.append(repr(x)[:120])
                lat.append(time.perf_counter() - t)
        await asyncio.gather(*(one(i, e) for i, e in enumerate(emails)))
        wall = time.perf_counter() - t0
    return {"n": len(emails), "wall_s": round(wall, 1), "p50": pct(lat, 50), "p95": pct(lat, 95), "max": max(lat),
            "errors": len(errors), "codes": dict(codes), "error_samples": errors[:5],
            "pass": not errors and pct(lat, 95) < 1.0}


def run_rush(client, hr, base, secret, seed, n, spread, offset):
    people = get(client, "/api/employees", headers=hr, timeout=120).json()
    pune = seed["sites"]["Pune Plant"]
    camera = seed["cameras"].get(f"{pune}:in", "cam-pune-in")
    pool = [p["email"] for p in people if p.get("location_id") == pune and p.get("role") == "employee"
            and p.get("is_active") is not False]
    paced = pool[offset:offset + n]
    burst = pool[offset + n:offset + 2 * n]
    out = {}
    for label, emails, spread_s in (("paced", paced, spread), ("burst", burst, 0)):
        res = asyncio.run(_rush(base, secret, emails, camera, spread_s))
        out[label] = res
        print(f"  camera rush {label}: {res['n']} people in {res['wall_s']}s  p50 {res['p50']:.3f}s  "
              f"p95 {res['p95']:.3f}s  max {res['max']:.3f}s  errors {res['errors']} {res['codes']}", flush=True)
        for e in res["error_samples"]:
            print("    ", e)
    return out


# ─────────────────────────────────────────────────────────────── report builder

def run_report(client, hr, seed, today):
    y, m = last_month(today)
    end = (date(y, m, 28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    att = {"dataset": "attendance",
           "fields": ["employee_name", "employee_code", "department", "site", "date", "status", "check_in",
                      "check_out", "worked_hours", "overtime_hours", "late"],
           "filters": [{"field": "date", "op": "between", "value": [seed["start"], end.isoformat()]}]}
    tpl = {"dataset": "payroll", "filters": [{"field": "pay_month", "op": "relative", "value": "last_month"}],
           "group_by": [{"field": "department"}, {"field": "currency"}],
           "aggregates": [{"fn": "sum", "field": "gross"}, {"fn": "sum", "field": "net"}, {"fn": "count"}],
           "sort": [{"field": "department", "dir": "asc"}]}
    out = []
    for label, path, body in (("6-month attendance export (xlsx)", "/api/report-builder/run",
                               {"definition": att, "format": "xlsx", "name": "Attendance 6 months"}),
                              ("Payroll cost by department: preview", "/api/report-builder/preview",
                               {"definition": tpl}),
                              ("Payroll cost by department: xlsx", "/api/report-builder/run",
                               {"definition": tpl, "format": "xlsx", "name": "Payroll cost"})):
        t = time.perf_counter()
        r = client.post(path, headers=hr, json=body, timeout=900)
        dt = time.perf_counter() - t
        row = {"name": label, "status": r.status_code, "seconds": round(dt, 2), "kb": round(len(r.content) / 1024),
               "rows": r.headers.get("X-Report-Rows"), "capped": r.headers.get("X-Report-Capped")}
        if path.endswith("preview") and r.status_code == 200:
            j = r.json()
            row.update(rows=j.get("total"), capped=j.get("capped"))
        if r.status_code >= 400:
            row["error"] = r.text[:200]
        out.append(row)
        print(f"  {label:45s} {r.status_code} {dt:7.2f}s {row['kb']} KB rows={row['rows']} capped={row['capped']}",
              flush=True)
    return out


# ─────────────────────────────────────────────────────────────── bulk import

def import_csv(existing_codes):
    cols = ["employee_code", "name", "phone", "role", "designation", "department", "pay_basis", "monthly_salary",
            "join_date", "nationality", "skill_grade", "outdoor", "language", "payment_mode"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for i in range(1500):
        w.writerow([f"NEW{i:05d}", f"New Worker {i}", f"+9198{i:08d}", "employee", "Machine operator", "Assembly",
                    "monthly", 16000 + i % 5000, "2026-11-01", "IN", "semi_skilled", "no", "hi", "bank"])
    for code in existing_codes[:500]:
        w.writerow([code, "", "", "", "Senior operator", "", "", "", "", "", "skilled", "", "", ""])
    return buf.getvalue().encode()


def run_import(client, hr):
    people = get(client, "/api/employees", headers=hr, timeout=120).json()
    codes = [p["employee_code"] for p in people if p.get("employee_code")]
    data = import_csv(codes)
    t = time.perf_counter()
    r = client.post("/api/imports/employees/check", headers=hr, files={"file": ("employees.csv", data, "text/csv")},
                    timeout=900)
    dt = time.perf_counter() - t
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    summary = {k: v for k, v in j.items() if not isinstance(v, (list, dict))}
    out = {"status": r.status_code, "seconds": round(dt, 2), "summary": summary,
           "error": None if r.status_code < 400 else r.text[:300]}
    print(f"  bulk import check, 2,000 rows: {r.status_code} in {dt:.2f}s {summary}", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8051")
    ap.add_argument("--seed", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "load_seed_out.json"))
    ap.add_argument("--part", default="api,payroll,rush,report,import")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--label", default="run")
    ap.add_argument("--out", default=None)
    ap.add_argument("--hr-email", default="admin@company.com")
    ap.add_argument("--hr-password", default="admin123")
    ap.add_argument("--webhook-secret", default="e2e-webhook-secret")
    ap.add_argument("--rush-people", type=int, default=300)
    ap.add_argument("--rush-seconds", type=float, default=60)
    ap.add_argument("--rush-offset", type=int, default=0, help="skip this many people (a fresh set per run)")
    ap.add_argument("--payroll-site", default="Chennai Plant")
    ap.add_argument("--payroll-run-id", type=int, default=None, help="attach to this everyone-run, already going")
    args = ap.parse_args()
    seed = json.load(open(args.seed))
    today = date.today()
    parts = set(args.part.split(","))
    client = httpx.Client(base_url=args.base, timeout=300)
    hr = login(client, args.hr_email, args.hr_password)
    heads = {"hr": hr, "mgr": login(client, seed["manager30"]["email"], seed["password"]),
             "emp": login(client, seed["employee"]["email"], seed["password"])}
    result = {"label": args.label, "date": today.isoformat()}
    if "api" in parts:
        print("API timings:")
        result["api"] = run_api(client, heads, seed, args.runs, today)
    if "payroll" in parts:
        y, m = last_month(today)
        print(f"Payroll run {m:02d}/{y}:")
        result["payroll_all"] = run_payroll(client, hr, {"year": y, "month": m, "run_id": args.payroll_run_id}
                                            if args.payroll_run_id else {"year": y, "month": m}, "everyone")
        result["payroll_site"] = run_payroll(client, hr, {"year": y, "month": m,
                                                          "location_id": seed["sites"][args.payroll_site]},
                                             args.payroll_site)
    if "rush" in parts:
        print("Camera rush:")
        result["rush"] = run_rush(client, hr, args.base, args.webhook_secret, seed, args.rush_people,
                                  args.rush_seconds, args.rush_offset)
    if "report" in parts:
        print("Report builder:")
        result["report"] = run_report(client, hr, seed, today)
    if "import" in parts:
        print("Bulk import:")
        result["import"] = run_import(client, hr)
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1, default=str)


if __name__ == "__main__":
    main()
