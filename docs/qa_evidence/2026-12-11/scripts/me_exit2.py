import json, os
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin
a = admin()
s2, r2 = a.post("/api/exits/2/approve", {"last_day": "2026-11-20", "shortfall": "waived"})
print("approve", s2, r2 if s2 >= 300 else (r2.get("status"), r2.get("last_day")))
p = json.load(open("me_plan.json")); p["exit"] = 2; json.dump(p, open("me_plan.json", "w"), indent=1)
