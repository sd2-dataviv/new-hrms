import json, os
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin, S
an = S("ananya@nimbuslabs.example")
st, x = an.post("/api/exits/resign", {"reason_code": "studies", "reason": "Higher studies"})
print("resign", st, x if st >= 300 else (x.get("id"), x.get("status")))
a = admin()
if st < 300:
    s2, r2 = a.post(f"/api/exits/{x['id']}/approve", {"last_day": "2026-11-20", "shortfall": "waive"})
    print("approve", s2, r2 if s2 >= 300 else (r2.get("status"), r2.get("last_day")))
    p = json.load(open("me_plan.json")); p["exit"] = x["id"]; json.dump(p, open("me_plan.json", "w"), indent=1)
