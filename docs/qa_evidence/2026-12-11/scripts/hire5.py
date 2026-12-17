import json, re, subprocess, httpx
from itco_api import S, admin, API
from mkpdf import make_pdf
st = json.load(open("hire_state.json")); cid = st["cid"]; token = st["offer_token"]
SIG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADwAAAAUCAYAAADRA14pAAAAuElEQVR42u2XwQ2AIAxFKQt4dAf3n8UdPDqBnkgIEqDw25LIv5hoUv7jN011bmmpWdt+PPFzRnkp2FmgUx+ELpjqvk6aATT48JKwVknnzgzvCAkabjH3XSPpmq8u4FYYTehSF6VnEvL2LKC5vgiZqiZ0TwBV4N6iUnW47csClkgG3Sk9vkgyDRQ00hNZTNaRST/qiTRS5UKj2reYcHyI1jrI2cJQnj4trb37au/iJou99qBc/9J/0gv/upfGQ7sM7QAAAABJRU5ErkJggg=="
def code(): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc",
    f"select body from message_logs where event='candidate_otp' and candidate_id={cid} order by id desc limit 1"], capture_output=True, text=True).stdout.strip()[:6]
def body(ev): return subprocess.run(["docker","exec","hrms-e2e2-db-1","psql","-U","hr_user","-d","hr_manager","-tAc",
    f"select body from message_logs where event='{ev}' and candidate_id={cid} order by id desc limit 1"], capture_output=True, text=True).stdout.strip()
hr = admin()
pub = httpx.Client(base_url=API, timeout=60)
r = pub.post(f"/api/public/offer/{token}/verify", json={"code": "000000"}); print("wrong code", r.status_code, r.json().get("detail") if r.status_code>=300 else "")
pub.post(f"/api/public/offer/{token}/otp")
r = pub.post(f"/api/public/offer/{token}/verify", json={"code": code()}); print("verify", r.status_code); sess = {"X-Link-Session": r.json()["session"]}
r = pub.get(f"/api/public/offer/{token}/letter", headers=sess); print("letter", r.status_code, str(r.json())[:300] if r.status_code==200 else r.text[:200])
r = pub.post(f"/api/public/offer/{token}/accept", headers=sess, json={"full_name": "Ishaan Bhatt", "drawing": SIG}); print("accept", r.status_code, r.text[:300])
r = hr.c.get(f"/api/offers/{st['oid']}/pdf"); print("signed offer pdf", r.status_code, len(r.content)); open("offer_ishaan_signed.pdf","wb").write(r.content)
s, cand = hr.get(f"/api/candidates/{cid}"); print("candidate now", cand.get("status"))
link = body("preboarding_link").split(" ")[-1]; jt = link.rstrip("/").split("/")[-1]; st["join_token"] = jt; print("join link", link[:60])
json.dump(st, open("hire_state.json","w"))
# the joiner fills in pre-boarding
J = f"/api/public/join/{jt}"
print("join hello", pub.get(J).json().get("first_name"))
pub.post(f"{J}/otp"); r = pub.post(f"{J}/verify", json={"code": code()}); js = {"X-Link-Session": r.json()["session"]}
f = pub.get(f"{J}/form", headers=js).json(); print("sections", [ (s.get("key"), s.get("required", None)) for s in f.get("sections", [])][:10], "docs needed", f.get("documents_required") or f.get("required_documents"))
def put(key, data):
    r = pub.put(f"{J}/sections/{key}", headers=js, json={"data": data}); print(" save", key, r.status_code, r.text[:250] if r.status_code>=300 else "")
put("personal", {"name_as_id": "Ishaan Bhatt", "dob": "1998-03-14", "gender": "male", "marital": "single", "father_or_spouse": "Rakesh Bhatt",
    "address": "14 3rd Cross, HSR Layout", "city": "Bengaluru", "state": "Karnataka", "postal_code": "560102",
    "emergency_name": "Rakesh Bhatt", "emergency_relation": "Father", "emergency_phone": "+919845098450"})
put("bank", {"holder": "Ishaan Bhatt", "account_number": "50100234567890", "account_number_again": "50100234567890", "ifsc": "HDFC0001234", "bank_name": "HDFC Bank"})
put("ids", {"pan": "BKTPB1234K", "aadhaar_last4": "4321", "uan": "101234567890"})
put("nominees", {"nominees": [{"name": "Rakesh Bhatt", "relation": "Father", "share": 100}]})
jpg = open("c:/Users/Abhishek/Downloads/HRMS/frontend/e2e/assets/photo.jpg","rb").read()
for kind, fn, data, mime in (("photo","photo.jpg",jpg,"image/jpeg"), ("pan_card","pan.pdf",make_pdf(["PAN BKTPB1234K"]),"application/pdf"),
                             ("aadhaar_masked","aadhaar.pdf",make_pdf(["Aadhaar XXXX XXXX 4321"]),"application/pdf"),
                             ("degree","degree.pdf",make_pdf(["B.Tech CSE"]),"application/pdf"), ("relieving_letter","relieving.pdf",make_pdf(["Relieved"]),"application/pdf")):
    r = pub.post(f"{J}/files", headers=js, data={"kind": kind}, files={"file": (fn, data, mime)}); print(" file", kind, r.status_code, r.text[:200] if r.status_code>=300 else "")
for slot in (1,2,3):
    r = pub.post(f"{J}/files", headers=js, data={"kind": "face", "slot": str(slot)}, files={"file": (f"face{slot}.jpg", jpg, "image/jpeg")}); print(" face", slot, r.status_code, r.text[:200] if r.status_code>=300 else "")
put("consent", {"accepted": True, "whatsapp_opt_in": True})
r = pub.post(f"{J}/submit", headers=js); print("submit", r.status_code, r.text[:300] if r.status_code>=300 else "ok")
