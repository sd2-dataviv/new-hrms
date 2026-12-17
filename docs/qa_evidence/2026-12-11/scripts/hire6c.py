import json, subprocess, httpx
from itco_api import API, admin
st = json.load(open("hire_state.json")); cid = st["cid"]; jt = st["join_token"]
SIG = open("hire4.py").read().split('SIG = "')[1].split('"')[0]
hr = admin()
def code(): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc",
    f"select body from message_logs where event='candidate_otp' and candidate_id={cid} order by id desc limit 1"], capture_output=True, text=True).stdout.strip()[:6]
pub = httpx.Client(base_url=API, timeout=60); J = f"/api/public/join/{jt}"
pub.post(f"{J}/otp"); js = {"X-Link-Session": pub.post(f"{J}/verify", json={"code": code()}).json()["session"]}
r = pub.get(f"{J}/appointment", headers=js); print("joiner letter", r.status_code, r.text[:250])
r = pub.post(f"{J}/appointment/accept", headers=js, json={"full_name": "Ishaan Bhatt", "drawing": SIG}); print("joiner signs", r.status_code, r.text[:200])
s, r = hr.post(f"/api/candidates/{cid}/appointment/countersign", {"drawing": SIG}); print("countersign", s, json.dumps(r)[:250])
s, c = hr.get(f"/api/candidates/{cid}"); print("candidate", c.get("status"))
