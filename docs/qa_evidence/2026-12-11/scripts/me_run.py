import json, os, time
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin
a = admin()
s, run = a.post("/api/payroll/run", {"year": 2026, "month": 11}, ok=(200, 201, 202))
for _ in range(80):
    _, p = a.get(f"/api/payroll/runs/{run['id']}")
    if p.get("status") != "running":
        break
    time.sleep(3)
print("run", p["status"], "total", p["total"], "ok", p["ok"], "warned", p["warned"], "failed", p["failed"])
for r in p["results"]:
    if r.get("error"):
        print("  ERROR", r["name"], r["error"])
json.dump(p, open("me_run.json", "w"), default=str, indent=1)
