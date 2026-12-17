import json
from itco_api import S, admin, CREDS
st = {}
hr = admin()
rahul = S("rahul@nimbuslabs.example")
print("msg provider", hr.get("/api/messaging/settings")[1].get("provider"))
s, r = rahul.post("/api/recruit/requisitions", {"location_id": 1, "department_id": 2, "designation": "Backend Engineer",
    "headcount": 1, "employment_type": "full_time", "budget_monthly": 110000, "reason": "new",
    "justification": "Second payments integration squad needs one more backend engineer.", "needed_by": "2027-01-31"})
print("req", s, json.dumps(r)[:300]); rid = r.get("id")
s, r = rahul.post(f"/api/recruit/requisitions/{rid}/submit"); print("submit", s, r.get("status") if isinstance(r, dict) else r, r.get("approver_name") if isinstance(r, dict) else "")
s, r = rahul.post(f"/api/recruit/requisitions/{rid}/approve"); print("rahul self-approve", s, str(r)[:200])
for who in ("kavya@nimbuslabs.example",):
    s, r = S(who).post(f"/api/recruit/requisitions/{rid}/approve", {"note": "OK, within plan"}); print(who, "approve", s, (r.get("status") if isinstance(r, dict) else r))
s, r = hr.get(f"/api/recruit/requisitions/{rid}"); print("req now", s, r.get("status"))
if r.get("status") != "approved":
    s, r = hr.post(f"/api/recruit/requisitions/{rid}/approve", {"note": "HR ok"}); print("hr approve", s, r.get("status") if isinstance(r, dict) else r)
s, v = hr.post(f"/api/recruit/requisitions/{rid}/vacancy", {"title": "Backend Engineer (Python)", "hiring_manager_id": 20, "recruiter_id": 17, "pay_disclosure": "range"})
print("vacancy", s, json.dumps(v)[:300]); vid = v.get("id")
s, v2 = hr.put(f"/api/recruit/vacancies/{vid}", {"description": "Build payment APIs in Python / FastAPI and Postgres.",
    "pay_basis": "monthly", "pay_min": 90000, "pay_target": 100000, "pay_max": 115000, "experience_min": 3, "notice_max_days": 60,
    "skills": [{"name": "Python", "weight": 3, "keywords": ["Python", "FastAPI"]}, {"name": "Postgres", "weight": 2, "keywords": ["Postgres", "SQL"]}],
    "rounds": [{"name": "Tech interview", "kind": "technical", "minutes": 60, "mode": "video", "interviewer_ids": [21], "scorecard": ["Python", "System design"]},
               {"name": "Manager round", "kind": "manager", "minutes": 30, "mode": "video", "interviewer_ids": [20], "scorecard": ["Ownership"]}],
    "is_public": True})
print("vacancy put", s, str(v2)[:200] if s >= 300 else "ok")
s, r = hr.post(f"/api/recruit/vacancies/{vid}/status", {"status": "open"}); print("open", s, r.get("status") if isinstance(r, dict) else r)
st.update(rid=rid, vid=vid)
json.dump(st, open("hire_state.json", "w"))
