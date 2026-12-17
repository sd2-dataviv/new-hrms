import json
from itco_api import admin, S
hr = admin(); nik = S("nikhil@nimbuslabs.example")
s, r = hr.put("/api/assets/categories/1", {"owners": [27]}); print("laptop owner", s, json.dumps(r)[:200])
s, r = nik.post("/api/journeys/tasks/11/done", {"note": "MacBook ready", "values": {"asset_id": 2}}); print("nikhil issue asset (pre-join)", s, json.dumps(r)[:400])
s, a = hr.get("/api/assets/2"); print("asset 2", a.get("status"), a.get("holder"))
