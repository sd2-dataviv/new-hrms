import os, json, time, httpx, re
from me_mfa_lib import totp
from itco_api import CREDS
API = "http://127.0.0.1:8051"
t = json.load(open("suresh_tok.json"))["token"]
su = httpx.Client(base_url=API, headers={"Authorization": "Bearer " + t}, timeout=60)
r = su.post("/api/payouts/batches", json={"source": "month", "year": 2026, "month": 11, "mode": "file"})
print("Suresh prepares", r.status_code, json.dumps({k: r.json().get(k) for k in ("id", "count", "total", "left_out")})[:400])
bid = r.json().get("id")
pr = httpx.Client(base_url=API, timeout=60)
d = pr.post("/api/auth/login", json={"email": "priya@nimbuslabs.example", "password": CREDS["admin"]}).json()
pr.headers["Authorization"] = "Bearer " + d["access_token"]
s = pr.post("/api/security/mfa/setup/start", json={}).json()["secret"]
time.sleep(31 - time.time() % 30)
print("Priya 2-step on", pr.post("/api/security/mfa/setup/confirm", json={"code": totp(s)}).status_code)
json.dump({"secret": s}, open("priya_totp.json", "w"))
time.sleep(31 - time.time() % 30)
a = pr.post(f"/api/payouts/batches/{bid}/approve", json={"code": totp(s), "method": "app"})
print("Priya approves", a.status_code, json.dumps({k: a.json().get(k) for k in ("status", "count", "total")}) if a.status_code < 300 else a.text[:300])
f = pr.get(f"/api/payouts/batches/{bid}/file")
print("file", f.status_code, f.content.decode()[:300])
