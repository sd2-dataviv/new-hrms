import os, json, subprocess, re
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin, S
su = S("suresh@nimbuslabs.example")
s, r = su.post("/api/payouts/batches/1/approve", {})
print("approve", s, json.dumps(r)[:300])
if s >= 300 and "code" in json.dumps(r).lower():
    s2, r2 = su.post("/api/payouts/batches/1/send-code", {})
    print("send-code", s2, json.dumps(r2)[:200])
    body = subprocess.run(["docker", "exec", "hrms-runs-db-1", "psql", "-U", "hr_user", "-d", "hr_manager", "-tAc",
                           "select body from message_logs where employee_id=35 order by id desc limit 1"], capture_output=True, text=True).stdout
    code = (re.search(r"\b(\d{6})\b", body) or [None, None])[1]
    print("code found", bool(code))
    s, r = su.post("/api/payouts/batches/1/approve", {"code": code, "method": "sms"})
    print("approve with code", s, json.dumps(r)[:300])
f = su.c.get("/api/payouts/batches/1/file")
print("bank file", f.status_code, f.headers.get("content-type"), f.headers.get("content-disposition"))
open("bank_nov.bin", "wb").write(f.content)
print(f.content[:400].decode("utf-8", "replace"))
