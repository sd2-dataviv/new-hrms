import json
from me_lib import priya
c = priya()
f = c.get("/api/compliance/files", params={"year":2026,"month":11}).json()
print("files", json.dumps({k: f[k] for k in ("pf","esi","bank","cash","drafts","below_min_wage")}))
ex = c.get("/api/exits/3").json()
jid = ex["journey_id"]; j = c.get(f"/api/journeys/{jid}").json()
for t in j["tasks"]:
    if t["status"] not in ("open","blocked"): continue
    vals = {"charge": 500, "charge_label": "ID card not returned"} if t["title"].startswith("Collect ID") else {}
    if t["title"].startswith("Collect the PPE"):
        r = c.post(f"/api/journeys/tasks/{t['id']}/skip", json={"note": "No PPE in an IT office"})
    else:
        r = c.post(f"/api/journeys/tasks/{t['id']}/done", json={"note": "done", "values": vals})
    print(r.status_code, t["title"], r.text[:150] if r.status_code >= 300 else "")
r = c.post("/api/exits/3/settlement", json={}); print("FnF", r.status_code); d = r.json(); print(json.dumps(d)[:600])
sid = d.get("settlement_id")
if sid:
    s = [x for x in c.get("/api/compliance/settlements").json() if x["id"] == sid][0]
    print(json.dumps(s, indent=1))
    json.dump(s, open("me_fnf.json","w"))
