import json, subprocess, httpx
from itco_api import API, admin
st = json.load(open("hire_state.json")); cid = st["cid"]; jt = st["join_token"]
hr = admin()
s, cur = hr.get("/api/preboarding/settings"); print("settings", json.dumps(cur)[:300])
secs = dict(cur["sections"]); secs["faces"] = False
s, r = hr.put("/api/preboarding/settings", {"sections": secs}); print("faces off", s, json.dumps(r)[:200])
def code(): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc",
    f"select body from message_logs where event='candidate_otp' and candidate_id={cid} order by id desc limit 1"], capture_output=True, text=True).stdout.strip()[:6]
pub = httpx.Client(base_url=API, timeout=60); J = f"/api/public/join/{jt}"
pub.post(f"{J}/otp"); js = {"X-Link-Session": pub.post(f"{J}/verify", json={"code": code()}).json()["session"]}
r = pub.post(f"{J}/submit", headers=js); print("submit", r.status_code, r.text[:300] if r.status_code >= 300 else "ok")
s, pb = hr.get(f"/api/candidates/{cid}/preboarding"); print("HR view", json.dumps({k: pb.get(k) for k in ("status","sections","submitted_at")})[:600])
print("bank masked?", json.dumps(pb.get("data", {}).get("bank"))[:200])
