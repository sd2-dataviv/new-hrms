import json
from itco_api import S, admin
st = json.load(open("hire_state.json")); app = st["app"]
hr = admin(); mo = S("mohammed@nimbuslabs.example"); ra = S("rahul@nimbuslabs.example")
s, r = hr.post(f"/api/recruit/applications/{app}/move", {"stage": "shortlisted"}); print("shortlist", s, r.get("stage") if isinstance(r, dict) else r)
def round_(n, when, who, crit, rec):
    s, iv = hr.post("/api/recruit/interviews", {"application_id": app, "round_no": n, "starts_at": when, "notify": True})
    print(f"round {n} scheduled", s, json.dumps(iv)[:300] if s >= 300 else iv.get("id"))
    iid = iv.get("id")
    s, x = hr.post(f"/api/recruit/interviews/{iid}/status", {"status": "done", "result": "pass", "notify": False}); print("  done (HR)", s, str(x)[:300] if s >= 300 else x.get("status"))
    s, sc = who.put(f"/api/recruit/interviews/{iid}/scorecard", {"ratings": [{"criterion": c, "score": 4, "note": "good"} for c in crit],
        "overall": 4, "recommendation": rec, "note": "Strong", "submit": True}); print("  scorecard", s, str(sc)[:300] if s >= 300 else "ok")
    return iid
st["iv1"] = round_(1, "2026-12-11T20:00:00", mo, ["Python", "System design"], "yes")
st["iv2"] = round_(2, "2026-12-11T21:30:00", ra, ["Ownership"], "strong_yes")
s, p = hr.get(f"/api/recruit/interviews/applications/{app}/panel"); print("panel", s, json.dumps(p)[:500])
json.dump(st, open("hire_state.json", "w"))
