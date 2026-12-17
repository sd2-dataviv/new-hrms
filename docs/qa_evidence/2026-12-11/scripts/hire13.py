import json
from itco_api import admin, S
hr = admin(); nik = S("nikhil@nimbuslabs.example"); lak = S("lakshmi@nimbuslabs.example")
s, lg = hr.get("/api/messaging/log?event=candidate_otp"); print("HR log candidate code now:", lg[0]["body"][:25] if lg else None)
s, r = nik.post("/api/journeys/tasks/11/done", {"note": "MacBook Air kept for Ishaan", "values": {"asset_id": 2}}); print("nikhil keeps LAP-0002", s, (r.get("status"), r.get("evidence")) if s < 300 else str(r)[:300])
s, r = hr.post("/api/assets/3/assign", {"employee_id": 22}); print("HR gives LAP-0003 to Sneha (free one)", s)
s, r = hr.post("/api/assets/3/return", {"condition": "good", "note": "test"}); print("  back to stock", s, str(r)[:150] if s>=300 else "")
s, r = hr.post("/api/assets/2/assign", {"employee_id": 22}); print("HR tries LAP-0002 for Sneha", s, str(r.get("detail") if isinstance(r, dict) else r)[:150])
s, r = lak.post("/api/journeys/tasks/12/done", {"note": "ID card printed", "values": {}}); print("lakshmi ID card", s)
ra = S("rahul@nimbuslabs.example")
s, r = ra.post("/api/journeys/tasks/13/done", {"note": "Buddy: Mohammed; first week plan shared", "values": {}}); print("rahul buddy", s, str(r)[:200] if s >= 300 else "")
s, r = hr.post("/api/journeys/tasks/14/done", {"note": "", "values": {}}); print("HR welcome WA", s, str(r)[:250] if s >= 300 else "")
s, j = hr.get("/api/journeys/2"); print("journey", j.get("progress"), [(t["title"][:22], t["status"]) for t in j["tasks"]])
