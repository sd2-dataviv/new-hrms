import os, json, subprocess
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin, S, CREDS
def q(sql):
    return subprocess.run(["docker", "exec", "hrms-runs-db-1", "psql", "-U", "hr_user", "-d", "hr_manager", "-tAc", sql],
                          capture_output=True, text=True).stdout.strip()
a = admin()
ids = [int(x) for x in q("select employee_id from payroll_records where year=2026 and month=11 and run_kind='regular'").split()]
s, r = a.post("/api/timesheets/sign", {"year": 2026, "month": 11, "employee_ids": [i for i in ids if i != 17], "note": "November closed", "confirm_pending": True})
print("Priya signs others", s, json.dumps(r)[:200])
try:
    su = S("suresh@nimbuslabs.example")
    s, r = su.post("/api/timesheets/sign", {"year": 2026, "month": 11, "employee_ids": [17], "confirm_pending": True})
    print("Suresh signs Priya", s, json.dumps(r)[:200])
except Exception as e:
    print("Suresh login:", str(e)[:200])
s, b = a.post("/api/payouts/batches", {"source": "month", "year": 2026, "month": 11, "mode": "file"}, ok=(200, 201))
print("payout batch", s, json.dumps({k: b.get(k) for k in ("id", "status", "label", "total", "count", "lines_count", "problems")} if isinstance(b, dict) else b)[:600])
if s < 300:
    bid = b["id"]
    _, full = a.get(f"/api/payouts/batches/{bid}")
    lines = full.get("lines", [])
    print("lines", len(lines), "sum", round(sum(float(l.get("amount") or 0) for l in lines), 2),
          "net sum", q("select sum(net_salary) from payroll_records where year=2026 and month=11 and status='final'"))
    bad = [ (l.get("name") or l.get("employee_name"), l.get("problem") or l.get("status")) for l in lines if l.get("problem") or l.get("status") not in ("ready","pending","queued",None)]
    print("lines with problems", bad[:8])
    s, ap = a.post(f"/api/payouts/batches/{bid}/approve", {})
    print("approve (maker = checker?)", s, json.dumps(ap)[:250])
