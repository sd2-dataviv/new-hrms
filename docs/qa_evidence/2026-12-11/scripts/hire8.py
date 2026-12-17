import json
from itco_api import admin
hr = admin()
s, r = hr.get("/api/candidates/2/hire-check"); print("hire-check", json.dumps(r, indent=1)[:1500])
s, r = hr.get("/api/hiring/code-series"); print("series", json.dumps(r)[:300])
s, r = hr.get("/api/journeys"); print("journeys", s, json.dumps(r)[:800])
s, r = hr.get("/api/journeys/owners"); print("owners", s, json.dumps(r)[:500])
s, r = hr.get("/api/journeys/templates"); print("templates", s, json.dumps([(t.get("id"), t.get("kind"), t.get("name"), t.get("steps_count") or len(t.get("steps", []))) for t in (r if isinstance(r, list) else r.get("items", []))]))
s, r = hr.get("/api/assets"); print("assets", s, json.dumps(r)[:600])
s, r = hr.get("/api/assets/meta"); print("asset meta", s, json.dumps(r)[:600])
