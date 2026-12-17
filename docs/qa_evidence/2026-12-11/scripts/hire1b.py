import json
from itco_api import S, admin
hr = admin()
s, v = hr.post("/api/recruit/requisitions/1/vacancy", {"title": "Backend Engineer (Python)", "hiring_manager_id": 20, "recruiter_id": 17})
print("vacancy", s, json.dumps(v)[:200]); vid = v["id"]
s, v2 = hr.put(f"/api/recruit/vacancies/{vid}", {"description": "Build payment APIs in Python / FastAPI and Postgres.",
    "pay_basis": "monthly", "pay_min": 90000, "pay_target": 100000, "pay_max": 115000, "pay_disclosure": "range", "experience_min": 3, "notice_max_days": 60,
    "skills": [{"name": "Python", "weight": 3, "keywords": ["Python", "FastAPI"]}, {"name": "Postgres", "weight": 2, "keywords": ["Postgres", "SQL"]}],
    "rounds": [{"name": "Tech interview", "kind": "technical", "minutes": 60, "mode": "video", "interviewer_ids": [21], "scorecard": ["Python", "System design"]},
               {"name": "Manager round", "kind": "manager", "minutes": 30, "mode": "video", "interviewer_ids": [20], "scorecard": ["Ownership"]}],
    "is_public": True})
print("vacancy put", s, str(v2)[:300] if s >= 300 else "ok")
s, r = hr.post(f"/api/recruit/vacancies/{vid}/status", {"status": "open"}); print("open", s, r.get("status") if isinstance(r, dict) else r)
json.dump({"rid": 1, "vid": vid}, open("hire_state.json", "w"))
