import os, json, subprocess, time
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin, S, CREDS
def q(sql):
    return subprocess.run(["docker", "exec", "hrms-runs-db-1", "psql", "-U", "hr_user", "-d", "hr_manager", "-tAc", sql],
                          capture_output=True, text=True).stdout.strip()
a = admin()
ids = [int(x) for x in q("select employee_id from payroll_records where year=2026 and month=11 and run_kind='regular'").split()]
s, r = a.post("/api/timesheets/sign", {"year": 2026, "month": 11, "employee_ids": ids, "note": "November closed", "confirm_pending": True})
print("sign-off", s, json.dumps(r)[:200])
# recompute after sign-off (so warnings are fresh), then finalise
s, run = a.post("/api/payroll/run", {"year": 2026, "month": 11}, ok=(200, 201, 202))
for _ in range(80):
    _, p = a.get(f"/api/payroll/runs/{run['id']}")
    if p.get("status") != "running": break
    time.sleep(3)
print("rerun", p["status"], p["ok"], p["warned"], p["failed"])
recs = [int(x) for x in q("select id from payroll_records where year=2026 and month=11 and run_kind='regular' and gross_salary > 0").split()]
s, r = a.post("/api/payroll/finalise", {"record_ids": recs})
print("finalise", s, json.dumps(r)[:300])
print("statuses", q("select status, count(*) from payroll_records where year=2026 and month=11 group by 1"))
rid = q("select id from payroll_records where year=2026 and month=11 and employee_id=20")
r = a.c.get(f"/api/payroll/record/{rid}/payslip.pdf")
print("Rahul payslip PDF", r.status_code, r.headers.get("content-type"), len(r.content), r.content[:4])
open("payslip_rahul.pdf", "wb").write(r.content)
rahul = S("rahul@nimbuslabs.example")
s, mine = rahul.get("/api/payroll/20")
print("Rahul sees own payslips", s, [ (x.get("month"), x.get("status"), x.get("net_salary")) for x in (mine if isinstance(mine, list) else mine.get("items", []))][:3])
s, other = rahul.get("/api/payroll/18")
print("Rahul opens Arjun's pay ->", s)
r = rahul.c.get(f"/api/payroll/record/{q('select id from payroll_records where year=2026 and month=11 and employee_id=18')}/payslip.pdf")
print("Rahul opens Arjun's payslip PDF ->", r.status_code)
s, b = a.post("/api/payouts/batches", {"source": "salary", "year": 2026, "month": 11, "mode": "file"}, ok=(200, 201))
print("payout batch", s, json.dumps(b)[:500])
json.dump({"batch": b.get("id") if isinstance(b, dict) else None}, open("me_close.json", "w"))
