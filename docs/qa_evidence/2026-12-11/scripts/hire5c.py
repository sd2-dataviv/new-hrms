import json, subprocess, httpx
from itco_api import API
from mkpdf import make_pdf
st = json.load(open("hire_state.json")); cid = st["cid"]; jt = st["join_token"]
def code(): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc",
    f"select body from message_logs where event='candidate_otp' and candidate_id={cid} order by id desc limit 1"], capture_output=True, text=True).stdout.strip()[:6]
pub = httpx.Client(base_url=API, timeout=60); J = f"/api/public/join/{jt}"
pub.post(f"{J}/otp"); js = {"X-Link-Session": pub.post(f"{J}/verify", json={"code": code()}).json()["session"]}
f = pub.get(f"{J}/form", headers=js).json()
print(json.dumps([x for x in f["files"] if x.get("kind") == "face"], indent=0)[:1500]); print("missing", f.get("missing"))
for kind, fn in (("education","degree.pdf"), ("relieving","relieving.pdf")):
    r = pub.post(f"{J}/files", headers=js, data={"kind": kind}, files={"file": (fn, make_pdf([kind]), "application/pdf")}); print(" file", kind, r.status_code)
