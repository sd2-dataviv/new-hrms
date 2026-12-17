import json, re, httpx
from itco_api import S, admin, API
st = json.load(open("hire_state.json")); app = st["app"]
SIG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADwAAAAUCAYAAADRA14pAAAAuElEQVR42u2XwQ2AIAxFKQt4dAf3n8UdPDqBnkgIEqDw25LIv5hoUv7jN011bmmpWdt+PPFzRnkp2FmgUx+ELpjqvk6aATT48JKwVknnzgzvCAkabjH3XSPpmq8u4FYYTehSF6VnEvL2LKC5vgiZqiZ0TwBV4N6iUnW47csClkgG3Sk9vkgyDRQ00hNZTNaRST/qiTRS5UKj2reYcHyI1jrI2cJQnj4trb37au/iJou99qBc/9J/0gv/upfGQ7sM7QAAAABJRU5ErkJggg=="
hr = admin()
s, c = hr.post(f"/api/recruit/interviews/applications/{app}/select", {"location_id": 1, "joining_date": "2026-12-21", "pay_basis": "monthly",
    "monthly_salary": 100000, "salary_structure_id": 2, "ctc_annual": 1320000, "shift_id": 1, "reporting_manager_id": 20,
    "department": "Engineering", "designation": "Backend Engineer", "employment_type": "full_time", "notes": "Offer at target", "tell": True})
print("select", s, json.dumps(c)[:500]); cid = c.get("candidate_id") or c.get("id"); st["cid"] = cid
s, cand = hr.get(f"/api/candidates/{cid}"); print("candidate", s, json.dumps({k: cand.get(k) for k in ("status","email","phone","monthly_salary","joining_date","employee_code","offer")})[:500])
s, o = hr.post(f"/api/candidates/{cid}/offer", {"expires_in_days": 7}); print("offer", s, json.dumps(o)[:300]); oid = o.get("id"); st["oid"] = oid
r = hr.c.get(f"/api/offers/{oid}/pdf"); print("offer pdf", r.status_code, r.headers.get("content-type"), len(r.content)); open("offer_ishaan.pdf","wb").write(r.content)
s, se = hr.post(f"/api/offers/{oid}/send"); print("send", s, json.dumps(se)[:300])
token = se["link"].rstrip("/").split("/")[-1]; st["offer_token"] = token
json.dump(st, open("hire_state.json", "w"))
pub = httpx.Client(base_url=API, timeout=60)
print("public view", pub.get(f"/api/public/offer/{token}").status_code)
print("otp", pub.post(f"/api/public/offer/{token}/otp").status_code)
s, log = hr.get(f"/api/messaging/log?candidate_id={cid}&event=candidate_otp")
code = re.search(r"\b\d{6}\b", log[0]["body"]); code = code.group(0) if code else None
print("code visible to HR in log?", bool(code), log[0]["body"][:80])
