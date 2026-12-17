import json, re, subprocess
from itco_api import admin, S
SIG = open("hire4.py").read().split('SIG = "')[1].split('"')[0]
def sql(q): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc", q], capture_output=True, text=True).stdout.strip()
hr = admin(); arjun = S("arjun@nimbuslabs.example")
s, r = hr.post("/api/agreements/1/cancel", {"reason": "made by mistake"}); print("cancel SR-0001", s)
s, r = arjun.post("/api/agreements/mine/4/sign", {"full_name": "Arjun Mehta", "drawing": SIG, "agree": True}); print("CEO sign", s, json.dumps(r)[:300])
if s >= 300 and "code" in json.dumps(r).lower():
    print(sql("select event, left(body,30) from message_logs where employee_id=18 order by id desc limit 3"))
s, ag = hr.get("/api/agreements/2"); print("status", ag.get("status"))
r = hr.c.get("/api/agreements/2/final"); print("final pdf", r.status_code, len(r.content)); open("nda_ishaan.pdf","wb").write(r.content)
