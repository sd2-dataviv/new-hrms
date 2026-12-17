import os, json, time, httpx
from me_mfa_lib import totp
from itco_api import CREDS
secret = json.load(open("suresh_totp.json"))["secret"]
c = httpx.Client(base_url="http://127.0.0.1:8051", timeout=60)
time.sleep(31 - time.time() % 30)
d = c.post("/api/auth/login", json={"email": "suresh@nimbuslabs.example", "password": CREDS["common"]}).json()
v = c.post("/api/auth/mfa/verify", json={"mfa_token": d["mfa_token"], "code": totp(secret)})
print("2-step sign-in", v.status_code)
c.headers["Authorization"] = "Bearer " + v.json()["access_token"]
time.sleep(31 - time.time() % 30)
r = c.post("/api/payouts/batches/1/approve", json={"code": totp(secret), "method": "app"})
print("approve", r.status_code, json.dumps({k: r.json().get(k) for k in ("status", "approved_by", "approved_method")})[:200])
f = c.get("/api/payouts/batches/1/file")
print("bank file", f.status_code, f.headers.get("content-disposition"))
open("bank_nov.bin", "wb").write(f.content)
lines = [l for l in f.content.decode("utf-8", "replace").splitlines() if l.strip()]
print("\n".join(l[:160] for l in lines[:3])); print("lines in file:", len(lines))
json.dump({"token": v.json()["access_token"]}, open("suresh_tok.json", "w"))
