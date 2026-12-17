import json
from itco_api import S, admin
st = json.load(open("hire_state.json")); app = st["app"]
hr = admin(); mo = S("mohammed@nimbuslabs.example"); ra = S("rahul@nimbuslabs.example")
for iid, who, crit, rec in ((1, mo, ["Python", "System design"], "yes"), (2, ra, ["Ownership"], "strong_yes")):
    s, sc = S("sneha@nimbuslabs.example").put(f"/api/recruit/interviews/{iid}/scorecard", {"overall": 1, "submit": True}); print("  outsider scorecard", s)
    s, sc = who.put(f"/api/recruit/interviews/{iid}/scorecard", {"ratings": [{"criterion": c, "score": 4, "note": "good"} for c in crit],
        "overall": 4, "recommendation": rec, "note": "Strong", "submit": True}); print(iid, "scorecard", s, str(sc)[:300] if s >= 300 else "ok")
    s, x = hr.post(f"/api/recruit/interviews/{iid}/status", {"status": "done", "result": "pass", "notify": False}); print(iid, "done", s, str(x)[:300] if s >= 300 else x.get("status"))
s, p = hr.get(f"/api/recruit/interviews/applications/{app}/panel"); print("panel", json.dumps({k: p.get(k) for k in p if k != "application"})[:700])
s, r = ra.get(f"/api/recruit/applications/{app}"); print("manager sees application", s, r.get("expected_pay") if isinstance(r, dict) else r)
