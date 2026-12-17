import json, re, subprocess, httpx
from itco_api import API, admin, S, CREDS
st = json.load(open("hire_state.json")); cid = st["cid"]
SIG = open("hire4.py").read().split('SIG = "')[1].split('"')[0]
def sql(q): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc", q], capture_output=True, text=True).stdout.strip()
hr = admin()
s, stt = hr.get("/api/agreements/starters/nda_employee"); print("fields", stt["fields"])
s, a = (lambda: None)() or hr.post("/api/agreements", {"title": "NDA - Ishaan Bhatt", "starter": "nda_employee", "entity_id": 1,
    "signers": [{"party": "candidate", "candidate_id": cid, "role": "signer"}, {"party": "employee", "employee_id": 18, "role": "company"}],
    "order": "sequential", "expires_in_days": 7, "message": "Please sign before your first day."})
print("agreement", s, json.dumps(a)[:400]); rid = a.get("id"); st["nda"] = rid
auto = set(json.load(open("auto.json"))) if False else set()
s, meta = hr.get("/api/agreements/meta"); auto = set(meta["auto_fields"])
vals = {"years_after": "2", "months_after": "12", "governing_law": "India", "city": "Bengaluru"}
need = [f for f in stt["fields"] if f not in auto]; print("to fill", need)
s, r = hr.put(f"/api/agreements/{rid}", {"fields": {f: vals.get(f, "x") for f in need}}); print("fill", s, str(r)[:200] if s>=300 else "")
s, r = hr.post(f"/api/agreements/{rid}/send"); print("send", s, json.dumps(r)[:300])
s, lg = hr.get("/api/messaging/log?event=sign_code"); print("HR log of sign codes (should be masked):", [x["body"][:20] for x in lg][:2] if isinstance(lg, list) else lg)
link = sql(f"select body from message_logs where event='sign_request' and candidate_id={cid} order by id desc limit 1")
m = re.search(r"/sign/([\w-]+)", link); print("sign link found", bool(m)); tok = m.group(1)
pub = httpx.Client(base_url=API, timeout=60); P = f"/api/public/sign/{tok}"
print("open", pub.get(P).status_code)
print("otp", pub.post(f"{P}/otp").status_code)
code = re.search(r"\b\d{6}\b", sql(f"select body from message_logs where event='sign_code' and candidate_id={cid} order by id desc limit 1") or "")
if not code:
    code = re.search(r"\b\d{6}\b", sql("select body from message_logs where event='sign_code' order by id desc limit 1"))
r = pub.post(f"{P}/verify", json={"code": code.group(0)}); print("verify", r.status_code, r.text[:150]); sess = {"X-Link-Session": r.json().get("session", "")}
r = pub.get(f"{P}/document", headers=sess); print("doc", r.status_code, r.text[:300])
r = pub.post(f"{P}/sign", headers=sess, json={"full_name": "Ishaan Bhatt", "drawing": SIG, "agree": True}); print("sign", r.status_code, r.text[:250])
arjun = S("arjun@nimbuslabs.example")
s, mine = arjun.get("/api/agreements/mine/list"); print("CEO to sign", s, json.dumps(mine)[:300])
sid = [x for x in mine if x.get("request_id") == rid or x.get("title","").startswith("NDA")][0]["id"] if isinstance(mine, list) and mine else None
s, r = arjun.post(f"/api/agreements/mine/{sid}/sign", {"full_name": "Arjun Mehta", "drawing": SIG, "agree": True}); print("CEO sign", s, json.dumps(r)[:300])
s, ag = hr.get(f"/api/agreements/{rid}"); print("status", ag.get("status"))
r = hr.c.get(f"/api/agreements/{rid}/final"); print("final pdf", r.status_code, len(r.content)); open("nda_ishaan.pdf","wb").write(r.content)
json.dump(st, open("hire_state.json","w"))
