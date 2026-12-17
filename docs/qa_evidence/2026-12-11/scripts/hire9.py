import json
from itco_api import admin, S
hr = admin()
s, j = hr.get("/api/journeys/2")
for t in j["tasks"]: print(t["id"], t["title"], "| owner:", t.get("owner"), "| to:", (t.get("assignee") or {}).get("name") if isinstance(t.get("assignee"), dict) else t.get("assignee_name"), "| due", t.get("due_date"), t.get("status"), t.get("type"))
s, tpl = hr.get("/api/journeys/templates/2"); print("factory tpl:", [x["title"] for x in tpl.get("steps", [])])
s, m = hr.get("/api/journeys/meta"); print("owner roles", json.dumps(m)[:600])
for who in ("nikhil", "lakshmi", "rahul"):
    s, r = S(f"{who}@nimbuslabs.example").get("/api/journeys/tasks/mine"); print(who, "my tasks", s, len(r) if isinstance(r, list) else r)
