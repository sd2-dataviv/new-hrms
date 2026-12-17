import json
from itco_api import admin, S
hr = admin()
s, r = hr.put("/api/journeys/owners", [{"owner": "it", "location_id": None, "person_id": 27}, {"owner": "admin", "location_id": None, "person_id": 36},
                                        {"owner": "finance", "location_id": None, "person_id": 35}])
print("owners", s, json.dumps(r)[:300])
nik = S("nikhil@nimbuslabs.example"); lak = S("lakshmi@nimbuslabs.example"); ra = S("rahul@nimbuslabs.example")
s, mine = nik.get("/api/journeys/tasks/mine"); print("nikhil tasks", [(t["id"], t["title"], t.get("type")) for t in mine])
s, mine = lak.get("/api/journeys/tasks/mine"); print("lakshmi tasks", [(t["id"], t["title"]) for t in mine])
# IT: accounts (webhook type), laptop (issue_asset)
s, r = nik.post("/api/journeys/tasks/10/done", {"note": "Google Workspace + GitHub + Slack created", "values": {}}); print("accounts done", s, str(r)[:300] if s >= 300 else "")
s, t11 = nik.get("/api/journeys/2"); print("nikhil can open journey?", s)
s, assets = nik.get("/api/assets"); print("nikhil sees assets", s, [(a["id"], a["tag"], a["status"]) for a in assets] if isinstance(assets, list) else str(assets)[:200])
