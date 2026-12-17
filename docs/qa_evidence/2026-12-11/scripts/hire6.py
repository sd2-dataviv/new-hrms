import json, subprocess, httpx
from itco_api import API, admin, S
st = json.load(open("hire_state.json")); cid = st["cid"]; jt = st["join_token"]
SIG = open("hire4.py").read().split('SIG = "')[1].split('"')[0]
hr = admin()
def code(): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc",
    f"select body from message_logs where event='candidate_otp' and candidate_id={cid} order by id desc limit 1"], capture_output=True, text=True).stdout.strip()[:6]
pub = httpx.Client(base_url=API, timeout=60); J = f"/api/public/join/{jt}"
def jsess():
    pub.post(f"{J}/otp"); return {"X-Link-Session": pub.post(f"{J}/verify", json={"code": code()}).json()["session"]}
# HR sends IDs back (PAN photo unclear), joiner fixes, HR verifies all
s, r = hr.post(f"/api/candidates/{cid}/preboarding/sections/ids/return", {"note": "PAN number does not match the PAN card photo"}); print("return ids", s)
js = jsess(); f = pub.get(f"{J}/form", headers=js).json(); print("joiner sees", f["sections"]["ids"])
r = pub.put(f"{J}/sections/ids", headers=js, json={"data": {"pan": "BKTPB1234L", "aadhaar_last4": "4321", "uan": "101234567890"}}); print("fix ids", r.status_code)
r = pub.post(f"{J}/submit", headers=js); print("resubmit", r.status_code, r.text[:200] if r.status_code>=300 else "")
for key in ("personal","bank","ids","nominees","documents","consent"):
    s, r = hr.post(f"/api/candidates/{cid}/preboarding/sections/{key}/verify"); print(" verify", key, s, str(r)[:150] if s>=300 else "")
s, r = hr.post(f"/api/candidates/{cid}/appointment"); print("appointment before BGV", s, str(r)[:200])
s, r = hr.put(f"/api/candidates/{cid}/bgv", {"status": "clear", "note": "Employment + education verified by AuthBridge"}); print("bgv", s)
s, r = hr.post(f"/api/candidates/{cid}/appointment"); print("appointment", s, json.dumps(r)[:250])
js = jsess()
r = pub.get(f"{J}/appointment", headers=js); print("joiner letter", r.status_code, r.text[:250])
r = pub.post(f"{J}/appointment/accept", headers=js, json={"full_name": "Ishaan Bhatt", "drawing": SIG}); print("joiner signs", r.status_code, r.text[:200])
s, r = hr.post(f"/api/candidates/{cid}/appointment/countersign", {"drawing": SIG}); print("countersign", s, json.dumps(r)[:250])
s, c = hr.get(f"/api/candidates/{cid}"); print("candidate", c.get("status"), c.get("ready_to_join") if isinstance(c, dict) else "")
