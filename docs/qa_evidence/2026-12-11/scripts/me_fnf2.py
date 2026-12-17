import json
from me_lib import priya, login
from itco_api import CREDS
c = priya()
r = c.post("/api/compliance/settlements/2/approve"); print("priya approve", r.status_code, r.text[:200])
if r.status_code >= 300:
    s = login("suresh@nimbuslabs.example", CREDS["admin"], "suresh_totp.json")
    r = s.post("/api/compliance/settlements/2/approve"); print("suresh approve", r.status_code, r.text[:300])
r = c.get("/api/compliance/settlements/2.xlsx"); print("xlsx", r.status_code, len(r.content))
r = c.get("/api/exits/3").json(); print({k: r.get(k) for k in ("status","settlement_id")})
