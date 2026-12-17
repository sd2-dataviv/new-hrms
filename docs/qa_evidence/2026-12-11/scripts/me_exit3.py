import json, os
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin
a = admin()
from itco_api import S
print("withdraw", S("ananya@nimbuslabs.example").post("/api/exits/2/withdraw", {})[0])
st, x = a.post("/api/exits", {"employee_id": 24, "kind": "other", "reason": "Left for higher studies (recorded late)", "last_day": "2026-11-20"})
print("HR exit", st, x if st >= 300 else (x.get("id"), x.get("status"), x.get("last_day")))
if st < 300:
    if x.get("status") not in ("approved",):
        s2, r2 = a.post(f"/api/exits/{x['id']}/approve", {"last_day": "2026-11-20", "shortfall": "waived"})
        print("approve", s2, r2 if s2 >= 300 else (r2.get("status"), r2.get("last_day")))
    p = json.load(open("me_plan.json")); p["exit"] = x["id"]; json.dump(p, open("me_plan.json", "w"), indent=1)
