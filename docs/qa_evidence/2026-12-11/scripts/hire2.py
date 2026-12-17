import json, time
from itco_api import S, admin
from mkpdf import make_pdf
st = json.load(open("hire_state.json")); vid = st["vid"]
hr = admin()
s, a = hr.post("/api/recruit/applicants", {"name": "Ishaan Bhatt", "phone": "+919845012345", "email": "ishaan.bhatt@example.com",
    "city": "Bengaluru", "experience_years": 4, "current_employer": "PayFlow Tech", "current_pay": 85000, "expected_pay": 105000,
    "notice_days": 30, "source": "referral", "referrer_id": 21, "consent": True, "entity_id": 1, "vacancy_id": vid})
print("applicant", s, json.dumps(a)[:400])
aid = a.get("applicant", a).get("id") if isinstance(a, dict) else None
app_id = a.get("application_id") if isinstance(a, dict) else None
pdf = make_pdf(["Ishaan Bhatt", "Backend Engineer, 4 years", "Python, FastAPI, Postgres, Redis", "PayFlow Tech 2022-2026", "B.Tech CSE, VTU 2022"])
r = hr.c.post(f"/api/recruit/applicants/{aid}/files", files={"file": ("ishaan_resume.pdf", pdf, "application/pdf")}, data={"kind": "resume"})
print("resume", r.status_code, r.text[:200])
s, ap = hr.get(f"/api/recruit/applications/{app_id}"); print("application", s, ap.get("stage"), ap.get("score"), ap.get("hr_reason"))
st.update(aid=aid, app=app_id); json.dump(st, open("hire_state.json", "w"))
