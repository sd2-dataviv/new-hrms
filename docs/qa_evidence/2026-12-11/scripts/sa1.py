import json, re, subprocess, httpx
from itco_api import API, admin, S
SIG = open("hire4.py").read().split('SIG = "')[1].split('"')[0]
E = "C:/Users/Abhishek/Downloads/HRMS/docs/qa_evidence/2026-12-11/documents/"
def sql(q): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc", q], capture_output=True, text=True).stdout.strip()
hr = admin()
r = hr.c.get("/api/offers/4/pdf"); print("appointment pdf", r.status_code, len(r.content)); open(E + "appointment_letter_ishaan_signed.pdf", "wb").write(r.content)
s, stt = hr.get("/api/agreements/starters/service_agreement"); s, meta = hr.get("/api/agreements/meta"); auto = set(meta["auto_fields"])
print("fields", stt["fields"], "| to fill:", [f for f in stt["fields"] if f not in auto])
s, a = hr.post("/api/agreements", {"title": "Service agreement - Kiran Rao (DevOps contractor)", "starter": "service_agreement", "entity_id": 1,
    "signers": [{"party": "outside", "role": "signer", "name": "Kiran Rao", "phone": "+919880011223", "email": "kiran.rao@example.com"},
                {"party": "employee", "employee_id": 18, "role": "company"}, {"party": "employee", "employee_id": 35, "role": "copy"}],
    "order": "sequential", "expires_in_days": 10, "message": "Please review and sign."})
print("create", s, str(a)[:200] if s >= 300 else (a["id"], a["number"], a["status"])); rid = a["id"]
s, r = hr.post(f"/api/agreements/{rid}/send"); print("send without blanks", s, (r.get("detail") if isinstance(r, dict) else r))
vals = {"scope": "Kubernetes cluster setup and CI/CD pipelines for the payments platform, with handover documentation.",
        "start_date": "1 January 2027", "end_date": "31 March 2027", "fee": "INR 1,50,000 a month", "payment_days": "15",
        "notice_days": "15", "governing_law": "India", "city": "Bengaluru", "address": "22 Indiranagar 2nd Stage, Bengaluru 560038"}
s, r = hr.put(f"/api/agreements/{rid}", {"fields": {f: vals.get(f, "x") for f in stt["fields"] if f not in auto or f == "address"}}); print("fill", s, str(r)[:200] if s >= 300 else "")
s, r = hr.post(f"/api/agreements/{rid}/send"); print("send", s, (r.get("status"), r.get("pages")) if s < 300 else str(r)[:300])
link = sql(f"select body from message_logs where event='sign_request' and \"to\" like '%11223' order by id desc limit 1")
tok = re.search(r"/sign/([\w-]+)", link).group(1)
pub = httpx.Client(base_url=API, timeout=60); P = f"/api/public/sign/{tok}"
print("open", pub.get(P).status_code, "| otp", pub.post(f"{P}/otp").status_code)
code = re.search(r"\b\d{6}\b", sql("select body from message_logs where event='sign_code' and \"to\" like '%11223' order by id desc limit 1")).group(0)
sess = {"X-Link-Session": pub.post(f"{P}/verify", json={"code": code}).json()["session"]}
r = pub.post(f"{P}/sign", headers=sess, json={"full_name": "Kiran Rao", "drawing": SIG, "agree": False}); print("sign without agree tick", r.status_code)
r = pub.post(f"{P}/sign", headers=sess, json={"full_name": "Someone Else", "drawing": SIG, "agree": True}); print("sign with a different name", r.status_code, r.text[:150])
r = pub.post(f"{P}/sign", headers=sess, json={"full_name": "Kiran Rao", "drawing": SIG, "agree": True}); print("contractor signs", r.status_code, r.text[:100])
arjun = S("arjun@nimbuslabs.example")
s, mine = arjun.get("/api/agreements/mine/list"); sid = [x["signer_id"] for x in mine["to_sign"] if x["request"]["id"] == rid][0]
s, r = arjun.post(f"/api/agreements/mine/{sid}/sign", {"full_name": "Arjun Mehta", "drawing": SIG, "agree": True}); print("CEO signs", s, r.get("status") if s < 300 else r)
s, ag = hr.get(f"/api/agreements/{rid}"); print("status", ag["status"], [(x["role"], x["name"], x["status"]) for x in ag["signers"]])
r = hr.c.get(f"/api/agreements/{rid}/final"); print("final", r.status_code, len(r.content)); open(E + "service_agreement_kiran_signed.pdf", "wb").write(r.content)
r = pub.get(f"{P}/final", headers=sess); print("contractor can download final copy", r.status_code)
print("copy recipient told:", sql("select count(*) from notifications where employee_id=35 and created_at > now() - interval '10 minutes'"))
