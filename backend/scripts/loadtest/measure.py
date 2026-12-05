"""
Load test 34 L: p50 / p95 with 20 users at once, against a stack filled by scripts/loadtest/seed.py.

Parts (--part, comma-separated; default all, in this order):
  camera   face events at --rate a second for --seconds: (1) the webhook POST /attendance/detected,
           open-loop (each event sent on time, whatever the answers); (2) the live link: the same rate
           into the face stub's /stub/detect, the HRMS's cursor read from the DB every second (backlog)
  pages    sign-in, dashboards, today's attendance, monthly attendance, employee list and search:
           --users workers at once, --reps calls each after one warm-up call
  payroll  POST /payroll/run for last month for everyone, timed by the server; then finalise all
  payslips payslip PDFs for every record of that run, --users at once
  bank     India NEFT file, UAE WPS SIF, KSA Mudad file

Run from backend/ with the host venv (httpx, psycopg2):
    .venv/Scripts/python scripts/loadtest/measure.py --label before --out ../load_before.json
Only for a disposable stack: it checks people in today, runs payroll and finalises it.
"""
import argparse
import asyncio
import collections
import json
import os
import random
import statistics
import sys
import time
from datetime import date, datetime, timedelta

import httpx

PAGE_TARGET = 1.0
RND = random.Random(34)


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100 * len(s) + 0.5)) - 1))
    return s[k]


def last_month(today):
    first = today.replace(day=1) - timedelta(days=1)
    return first.year, first.month


async def login(c, email, password):
    r = await c.post("/api/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    d = r.json()
    if "access_token" not in d:
        sys.exit(f"Login for {email} needs more than a password (MFA?): {list(d)}")
    return {"Authorization": f"Bearer {d['access_token']}"}


# ─────────────────────────────────────────────────────────────── load runner

async def timed(c, method, path, headers=None, body=None, timeout=300):
    t = time.perf_counter()
    try:
        r = await c.request(method, path, headers=headers, json=body, timeout=timeout)
        return time.perf_counter() - t, r.status_code, len(r.content)
    except httpx.HTTPError as x:
        return time.perf_counter() - t, f"exc {type(x).__name__}", 0


async def scenario(c, name, make, users, reps, target=PAGE_TARGET):
    """make(worker, i) -> (method, path, headers, body). One warm-up call, then users x reps at once."""
    m, p, h, b = make(0, -1)
    await timed(c, m, p, h, b)
    lat, codes, size = [], collections.Counter(), 0
    t0 = time.perf_counter()

    async def worker(w):
        nonlocal size
        for i in range(reps):
            m, p, h, b = make(w, i)
            dt, code, n = await timed(c, m, p, h, b)
            lat.append(dt)
            codes[code] += 1
            size = max(size, n)
    await asyncio.gather(*(worker(w) for w in range(users)))
    wall = time.perf_counter() - t0
    bad = sum(v for k, v in codes.items() if not (isinstance(k, int) and k < 400))
    row = {"name": name, "n": len(lat), "p50": pct(lat, 50), "p95": pct(lat, 95), "max": max(lat),
           "rps": round(len(lat) / wall, 1), "kb": round(size / 1024), "errors": bad, "codes": dict(codes),
           "target": target}
    row["pass"] = bad == 0 and (target is None or row["p95"] < target)
    print(f"  {name:48s} n={row['n']:4d} p50 {row['p50']:6.2f}s p95 {row['p95']:6.2f}s max {row['max']:6.2f}s "
          f"{row['rps']:6.1f}/s {row['kb']:6d} KB err {bad} {'PASS' if row['pass'] else 'FAIL'}"
          + (f" {dict(codes)}" if bad else ""), flush=True)
    return row


# ─────────────────────────────────────────────────────────────── pages

HEAVY = ("timesheets, everyone",)     # whole-company month views: at most 5 users, 1 call each (memory of the test VM)


async def run_pages(c, ctx, users, reps, only=None):
    y, m = last_month(date.today())
    hr, emps, people = ctx["hr_heads"], ctx["emp_heads"], ctx["people"]
    names = [p["name"].split()[-1] for p in people[:400]]
    ids = [p["id"] for p in people]
    pw = ctx["password"]
    logins = ctx["emp_emails"]

    def as_hr(path):
        return lambda w, i: ("GET", path, hr[w % len(hr)], None)

    def as_emp(path):
        return lambda w, i: ("GET", path, emps[w % len(emps)], None)

    cases = [
        ("Sign-in", lambda w, i: ("POST", "/api/auth/login", None,
                                  {"email": logins[(w * reps + i) % len(logins)], "password": pw})),
        ("HR dashboard: analytics/dashboard", as_hr("/api/analytics/dashboard")),
        ("HR dashboard: analytics/productivity", as_hr("/api/analytics/productivity")),
        ("Employee dashboard: analytics/me/summary", as_emp("/api/analytics/me/summary")),
        ("Today's attendance: daily-punches (HR)", as_hr("/api/attendance/daily-punches")),
        ("Today's attendance: attendance/today (HR)", as_hr("/api/attendance/today")),
        ("Monthly attendance report, one person", lambda w, i: (
            "GET", f"/api/attendance/monthly-report/{RND.choice(ids)}?month={m}&year={y}", hr[w % len(hr)], None)),
        ("Monthly attendance: org analytics", as_hr(f"/api/analytics/org/attendance?month={m}&year={y}")),
        ("Monthly attendance: timesheets, everyone", as_hr(f"/api/timesheets?year={y}&month={m}")),
        ("Employee list (all)", as_hr("/api/employees")),
        ("Search (top bar)", lambda w, i: ("GET", f"/api/search?q={RND.choice(names)}", hr[w % len(hr)], None)),
    ]
    # 34 S: the pages as they load now (one site, a page at a time) and the light picker
    sites = [l["id"] for l in (await c.get("/api/locations", headers=hr[0])).json() if l.get("is_active")]

    def at_site(path):
        return lambda w, i: ("GET", path.format(site=sites[(w + i) % len(sites)]), hr[w % len(hr)], None)
    cases += [
        ("34 S daily-punches, a site, page 1 of 100", at_site("/api/attendance/daily-punches?location_id={site}&page=1&size=100")),
        ("34 S daily-punches, all sites, page 1 of 100", as_hr("/api/attendance/daily-punches?page=1&size=100")),
        ("34 S attendance/today, a site, page 1 of 100", at_site("/api/attendance/today?location_id={site}&page=1&size=100")),
        ("34 S timesheets, page 1 of 50", as_hr(f"/api/timesheets?year={y}&month={m}&page=1&size=50")),
        ("34 S timesheets, a site, page 1 of 50", at_site(f"/api/timesheets?year={y}&month={m}&location_id={{site}}&page=1&size=50")),
        ("34 S employee list, page 1 of 50", as_hr("/api/employees?page=1&size=50")),
        ("34 S employee list, search", lambda w, i: ("GET", f"/api/employees?page=1&size=50&q={RND.choice(names)}",
                                                     hr[w % len(hr)], None)),
        ("34 S picker, search as you type", lambda w, i: ("GET", f"/api/employees/pick?q={RND.choice(names)[:3]}",
                                                          hr[w % len(hr)], None)),
        ("34 S picker, light list (all)", as_hr("/api/employees/pick?all=true")),
    ]
    out = []
    for name, make in cases:
        if only and not any(o.lower() in name.lower() for o in only):
            continue
        if any(h in name for h in HEAVY):
            out.append(await scenario(c, name + " (5 users x 1)", make, min(users, 5), 1))
        else:
            out.append(await scenario(c, name, make, users, reps))
    return out


# ─────────────────────────────────────────────────────────────── camera events

def reset_today(db_url):
    """Today's attendance rows go (their punches with them), so each run starts from an empty morning."""
    import psycopg2
    conn = psycopg2.connect(db_url)
    with conn, conn.cursor() as cur:
        cur.execute("DELETE FROM attendance_logs WHERE date >= current_date")
        n = cur.rowcount
    conn.close()
    print(f"  reset: {n} attendance days of today removed", flush=True)


async def run_camera(c, ctx, rate, seconds, face_url, db_url, secret):
    reset_today(db_url)
    n = int(rate * seconds)
    people = [p for p in ctx["people"] if p.get("location_id") in ctx["cam_in"]]
    RND.shuffle(people)
    out = {}

    # 1) the webhook, open-loop
    batch = people[:n]
    lat, codes, inflight, peak = [], collections.Counter(), 0, 0
    t0 = time.perf_counter()

    async def one(i, p):
        nonlocal inflight, peak
        await asyncio.sleep(max(0.0, t0 + i / rate - time.perf_counter()))
        inflight += 1
        peak = max(peak, inflight)
        t = time.perf_counter()
        try:
            r = await c.post("/api/attendance/detected", headers={"X-Webhook-Secret": secret}, timeout=120,
                             json={"email": p["email"], "camera_id": ctx["cam_in"][p["location_id"]],
                                   "confidence": 0.93})
            codes[r.status_code] += 1
        except httpx.HTTPError as x:
            codes[f"exc {type(x).__name__}"] += 1
        lat.append(time.perf_counter() - t)
        inflight -= 1
    await asyncio.gather(*(one(i, p) for i, p in enumerate(batch)))
    wall = time.perf_counter() - t0
    bad = sum(v for k, v in codes.items() if k != 200)
    out["webhook"] = {"events": n, "rate": rate, "wall_s": round(wall, 1), "handled_per_s": round(n / wall, 1),
                      "p50": pct(lat, 50), "p95": pct(lat, 95), "max": max(lat), "peak_in_flight": peak,
                      "errors": bad, "codes": dict(codes),
                      "pass": bad == 0 and wall < seconds + 2 and pct(lat, 95) < 1.0}
    w = out["webhook"]
    print(f"  webhook {n} events at {rate}/s: done in {w['wall_s']}s ({w['handled_per_s']}/s), p50 {w['p50']:.3f}s "
          f"p95 {w['p95']:.3f}s max {w['max']:.2f}s, peak in flight {peak}, errors {bad} "
          f"{'PASS' if w['pass'] else 'FAIL'}", flush=True)

    # 2) the live link: events into the stub, the HRMS's cursor from the DB
    import psycopg2
    conn = psycopg2.connect(db_url)
    conn.autocommit = True

    def cursor():
        with conn.cursor() as cur:
            cur.execute("SELECT value FROM app_settings WHERE key = 'model_link_cursor:default'")
            row = cur.fetchone()
        v = row[0] if row else None
        v = json.loads(v) if isinstance(v, str) else v
        return int((v or {}).get("last_id") or 0)

    async with httpx.AsyncClient(base_url=face_url, timeout=30) as stub:
        start_id = len((await stub.get("/stub/detect")).json()["items"])
        if cursor() != start_id:          # the stub was restarted (its list is in memory): line the cursor up
            with conn.cursor() as cur:
                cur.execute("UPDATE app_settings SET value = %s WHERE key = 'model_link_cursor:default'",
                            (json.dumps({"log_id": "stub-log", "last_id": start_id}),))
            print(f"  link: cursor set to the stub's last id {start_id}", flush=True)
        batch = people[:n]
        samples, sent = [], 0
        t0 = time.perf_counter()

        async def push(i, p):
            nonlocal sent
            await asyncio.sleep(max(0.0, t0 + i / rate - time.perf_counter()))
            await stub.post("/stub/detect", json={"email": p["email"], "name": p["name"],
                                                  "camera_id": ctx["cam_out"][p["location_id"]]})
            sent += 1

        async def watch():
            while True:
                await asyncio.sleep(1)
                done = cursor() - start_id
                samples.append((round(time.perf_counter() - t0, 1), sent, done, sent - done))
                if sent >= n and done >= n:
                    return
                if time.perf_counter() - t0 > seconds * 20 + 120:
                    return
        await asyncio.gather(watch(), *(push(i, p) for i, p in enumerate(batch)))
    conn.close()
    end = samples[-1]
    sent_end = next((s for s in samples if s[1] >= n), end)
    backlog_peak = max(s[3] for s in samples)
    out["link"] = {"events": n, "rate": rate, "drained_at_s": end[0], "send_window_s": sent_end[0],
                   "processed_per_s": round(n / end[0], 1), "backlog_peak": backlog_peak,
                   "backlog_when_sending_stopped": sent_end[3], "samples": samples[:: max(1, len(samples) // 20)],
                   "pass": end[2] >= n and end[0] <= seconds + 3}
    li = out["link"]
    print(f"  live link {n} events at {rate}/s: all processed after {li['drained_at_s']}s "
          f"({li['processed_per_s']}/s), backlog peak {backlog_peak}, at send end {li['backlog_when_sending_stopped']} "
          f"{'PASS' if li['pass'] else 'FAIL'}", flush=True)
    return out


# ─────────────────────────────────────────────────────────────── payroll, payslips, bank files

async def run_payroll(c, hr, y, m):
    r = await c.post("/api/payroll/run", headers=hr, json={"year": y, "month": m})
    if r.status_code >= 400:
        return {"error": f"{r.status_code} {r.text[:200]}"}
    run_id = r.json()["id"]
    t0 = time.perf_counter()
    while True:
        await asyncio.sleep(3)
        cur = (await c.get(f"/api/payroll/runs/{run_id}/progress", headers=hr)).json()
        if cur["status"] != "running":
            break
        if time.perf_counter() - t0 > 7200:
            return {"run_id": run_id, "error": "still running after 2 h"}
    secs = time.perf_counter() - t0
    if cur.get("started_at") and cur.get("finished_at"):
        secs = (datetime.fromisoformat(cur["finished_at"]) - datetime.fromisoformat(cur["started_at"])).total_seconds()
    t = time.perf_counter()
    d = (await c.get(f"/api/payroll/runs/{run_id}", headers=hr, timeout=600)).json()
    detail_s = time.perf_counter() - t
    fails = collections.Counter((x.get("error") or "")[:90] for x in d.get("results") or [] if x.get("status") == "failed")
    out = {"run_id": run_id, "status": d["status"], "total": d["total"], "ok": d["ok"], "warned": d["warned"],
           "failed": d["failed"], "seconds": round(secs, 1), "per_person_ms": round(1000 * secs / max(1, d["total"]), 1),
           "detail_s": round(detail_s, 2), "top_failures": fails.most_common(5),
           "record_ids": [x["record_id"] for x in d.get("results") or [] if x.get("record_id")]}
    print(f"  payroll {m:02d}/{y}: {out['total']} people in {out['seconds']}s ({out['per_person_ms']} ms each): "
          f"ok {out['ok']}, warned {out['warned']}, failed {out['failed']}; run detail {out['detail_s']}s "
          f"{'PASS' if secs < 300 else 'FAIL'}", flush=True)
    for f, k in out["top_failures"]:
        print(f"    failed x{k}: {f}")
    if out["record_ids"]:
        out.update(await finalise(c, hr, out["record_ids"]))
    return out


async def finalise(c, hr, ids, chunk=1000):
    """Draft -> final in chunks of 1,000 (the endpoint takes at most 5,000), as HR would in a few clicks."""
    t, done, errs = time.perf_counter(), 0, []
    for i in range(0, len(ids), chunk):
        r = await c.post("/api/payroll/finalise", headers=hr, json={"record_ids": ids[i:i + chunk]}, timeout=3600)
        if r.status_code < 400:
            done += r.json().get("finalised") or 0
        else:
            errs.append(f"{r.status_code} {r.text[:200]}")
    out = {"finalise_s": round(time.perf_counter() - t, 1), "finalised": done, "finalise_errors": errs}
    print(f"  finalise {len(ids)} records: {done} in {out['finalise_s']}s {errs[:1] or ''}", flush=True)
    return out


async def run_payslips(c, hr_heads, record_ids, users, limit):
    ids = record_ids[:limit] if limit else record_ids
    q = collections.deque(ids)
    lat, codes, size = [], collections.Counter(), 0
    t0 = time.perf_counter()

    async def worker(w):
        nonlocal size
        while q:
            rid = q.popleft()
            dt, code, n = await timed(c, "GET", f"/api/payroll/record/{rid}/payslip.pdf", hr_heads[w % len(hr_heads)])
            lat.append(dt)
            codes[code] += 1
            size += n
    await asyncio.gather(*(worker(w) for w in range(users)))
    wall = time.perf_counter() - t0
    bad = sum(v for k, v in codes.items() if k != 200)
    out = {"pdfs": len(ids), "wall_s": round(wall, 1), "per_s": round(len(ids) / wall, 1), "p50": pct(lat, 50),
           "p95": pct(lat, 95), "max": max(lat), "mb": round(size / 2 ** 20, 1), "errors": bad, "codes": dict(codes)}
    print(f"  payslip PDFs: {len(ids)} in {out['wall_s']}s ({out['per_s']}/s), p50 {out['p50']:.2f}s "
          f"p95 {out['p95']:.2f}s, {out['mb']} MB, errors {bad}", flush=True)
    return out


async def run_bank(c, hr, ents, y, m, reps=5):
    cases = [("India NEFT bank file (csv)", f"/api/compliance/bank-file.csv?year={y}&month={m}&entity_id={ents['india']}"),
             ("UAE WPS SIF", f"/api/gulf/wps-sif?entity_id={ents['uae']}&year={y}&month={m}"),
             ("KSA Mudad (xlsx)", f"/api/gulf/mudad.xlsx?entity_id={ents['ksa']}&year={y}&month={m}")]
    out = []
    for name, path in cases:
        await timed(c, "GET", path, hr)
        lat, code, n = [], None, 0
        for _ in range(reps):
            dt, code, n = await timed(c, "GET", path, hr)
            lat.append(dt)
        row = {"name": name, "p50": pct(lat, 50), "p95": pct(lat, 95), "status": code, "kb": round(n / 1024)}
        out.append(row)
        print(f"  {name:30s} {code} {row['kb']} KB p50 {row['p50']:.2f}s p95 {row['p95']:.2f}s", flush=True)
    return out


# ─────────────────────────────────────────────────────────────── main

async def run_ids(c, hr, result, y, m):
    """The record ids of this measurement's payroll run, else of the last finished run of the month."""
    ids = (result.get("payroll") or {}).get("record_ids")
    if ids:
        return ids
    runs = (await c.get("/api/payroll/runs", headers=hr)).json()
    run = next(r for r in runs if r["year"] == y and r["month"] == m and r["status"] != "running")
    d = (await c.get(f"/api/payroll/runs/{run['id']}", headers=hr, timeout=600)).json()
    return [x["record_id"] for x in d["results"] if x.get("record_id")]


async def main_async(args):
    seed = json.load(open(args.seed))
    y, m = last_month(date.today())
    parts = args.part.split(",")
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=100)
    async with httpx.AsyncClient(base_url=args.base, timeout=300, limits=limits) as c:
        admin = await login(c, args.hr_email, args.hr_password)
        people = (await c.get("/api/employees", headers=admin)).json()
        people = [p for p in people if p.get("is_active") is not False]
        hr_people = [p for p in people if p.get("designation") == "HR Executive" and p.get("role") == "admin"
                     and p.get("hr_role") in (None, "full")
                     and p.get("location_id") in (seed["sites"]["Pune Plant"], seed["sites"]["Chennai Plant"])]
        hr_heads = [admin]
        for p in hr_people[:args.users - 1]:
            try:
                hr_heads.append(await login(c, p["email"], seed["password"]))
            except httpx.HTTPError:
                pass
        emp_emails = [p["email"] for p in people if "@acme-load" in (p.get("email") or "") and p.get("role") == "employee"]
        emp_heads = [await login(c, e, seed["password"]) for e in emp_emails[:args.users]]
        cams = seed["cameras"]
        ctx = {"people": [p for p in people if p.get("role") == "employee"], "hr_heads": hr_heads,
               "emp_heads": emp_heads, "emp_emails": emp_emails[:200], "password": seed["password"],
               "cam_in": {int(k.split(":")[0]): v for k, v in cams.items() if k.endswith(":in")},
               "cam_out": {int(k.split(":")[0]): v for k, v in cams.items() if k.endswith(":out")}}
        print(f"{len(people)} people; {len(hr_heads)} HR sessions, {len(emp_heads)} employee sessions", flush=True)
        result = {"label": args.label, "at": datetime.now().isoformat(timespec="seconds"), "users": args.users}
        for part in parts:
            if part == "camera":
                print("Camera events:")
                result["camera"] = await run_camera(c, ctx, args.rate, args.seconds, args.face, args.db,
                                                    args.webhook_secret)
            elif part == "pages":
                print(f"Pages ({args.users} users at once, {args.reps} calls each):")
                result["pages"] = await run_pages(c, ctx, args.users, args.reps,
                                                  args.only.split(",") if args.only else None)
            elif part == "payroll":
                print("Payroll:")
                result["payroll"] = await run_payroll(c, admin, y, m)
            elif part == "finalise":
                print("Finalise:")
                result["finalise"] = await finalise(c, admin, await run_ids(c, admin, result, y, m))
            elif part == "payslips":
                print("Payslips:")
                ids = await run_ids(c, admin, result, y, m)
                result["payslips"] = await run_payslips(c, [admin], ids, args.users, args.payslips)
            elif part == "bank":
                print("Bank files:")
                result["bank"] = await run_bank(c, admin, seed["entities"], y, m)
        if "payroll" in result:
            result["payroll"].pop("record_ids", None)
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1, default=str)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8051")
    ap.add_argument("--face", default="http://localhost:9051")
    ap.add_argument("--db", default="postgresql://hr_user:hr_password@localhost:5480/hr_manager")
    ap.add_argument("--seed", default=os.path.join(here, "seed_out.json"))
    ap.add_argument("--part", default="camera,pages,payroll,payslips,bank",
                    help="camera, pages, payroll (runs and finalises), finalise, payslips, bank")
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--only", default=None, help="pages whose name has one of these words (comma-separated)")
    ap.add_argument("--rate", type=float, default=50)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--payslips", type=int, default=0, help="at most this many PDFs (0 = every record)")
    ap.add_argument("--label", default="run")
    ap.add_argument("--out", default=None)
    ap.add_argument("--hr-email", default="admin@company.com")
    ap.add_argument("--hr-password", default="admin123")
    ap.add_argument("--webhook-secret", default="e2e-webhook-secret")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
