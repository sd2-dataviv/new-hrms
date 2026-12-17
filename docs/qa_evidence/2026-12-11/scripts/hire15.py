import json, httpx
from itco_api import API, CREDS, admin
c = httpx.Client(base_url=API, timeout=60)
email = "ishaan.bhatt@example.com"
r = c.post("/api/auth/login", json={"email": "NL-0021", "password": CREDS["ishaan_temp"]}); print("login by code", r.status_code, {k: r.json().get(k) for k in ("must_change_password",) } if r.status_code == 200 else r.text[:150])
r = c.post("/api/auth/login", json={"email": email, "password": CREDS["ishaan_temp"]}); d = r.json()
print("login by email", r.status_code, "must change:", d.get("must_change_password") or (d.get("user") or {}).get("must_change_password"))
c.headers["Authorization"] = "Bearer " + d["access_token"]
print("before change, my payslips:", c.get("/api/payroll/me").status_code)
r = c.post("/api/auth/change-password", json={"current_password": CREDS["ishaan_temp"], "new_password": "short"}); print("weak pw", r.status_code)
r = c.post("/api/auth/change-password", json={"current_password": CREDS["ishaan_temp"], "new_password": CREDS["ishaan"]}); print("change", r.status_code, r.text[:120] if r.status_code >= 300 else "")
c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
r = c.post("/api/auth/login", json={"email": email, "password": CREDS["ishaan_temp"]}); print("old temp pw now", r.status_code)
me = c.get("/api/auth/me").json(); print("me", {k: me.get(k) for k in ("name","employee_code","role","must_change_password")})
ps = c.get("/api/attendance/punch-state").json(); print("punch-state", {k: ps.get(k) for k in ("punch_method","state","next","can_punch") if k in ps})
r = c.post("/api/face/punch", json={"kind": "in", "client_uuid": "ishaan-day1-in-0001"}); print("button punch in", r.status_code, r.text[:200])
a = c.get("/api/assets/mine").json(); print("my assets", [(x["tag"], x["status"], x.get("acknowledged_at")) for x in (a if isinstance(a, list) else a.get("items", []))])
print("ack laptop", c.post("/api/assets/2/acknowledge").status_code)
t = c.get("/api/journeys/tasks/mine").json(); print("my tasks", [(x["id"], x["title"], x["type"]) for x in t])
for x in t:
    if x["type"] == "acknowledge":
        r = c.post(f"/api/journeys/tasks/{x['id']}/done", json={"values": {}}); print("accept policies", r.status_code, r.text[:150] if r.status_code >= 300 else "")
n = c.get("/api/notifications/me").json(); print("notifications", [x.get("title") for x in (n if isinstance(n, list) else n.get("items", []))][:6])
hr = admin()
s, r = hr.post("/api/journeys/tasks/18/skip", {"note": "Office uses the punch button: no face needed"}); print("HR skips face task", s)
s, j = hr.get("/api/journeys/2"); print("journey progress", j.get("progress"), [(x["title"][:20], x["status"]) for x in j["tasks"]])
s, ra = hr.get("/api/attendance/today") ; 
