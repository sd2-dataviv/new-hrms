import json, time, httpx
from me_mfa_lib import totp
from itco_api import CREDS
API = "http://127.0.0.1:8051"
_used = {}
def login(email, pw, secret_file=None):
    c = httpx.Client(base_url=API, timeout=120)
    d = c.post("/api/auth/login", json={"email": email, "password": pw}).json()
    if d.get("mfa_required"):
        s = json.load(open(secret_file))["secret"]
        time.sleep(31 - time.time() % 30)
        while True:
            code = totp(s)
            if _used.get(s) != code: break
            time.sleep(31 - time.time() % 30)
        _used[s] = code
        d = c.post("/api/auth/mfa/verify", json={"mfa_token": d["mfa_token"], "code": code}).json()
    c.headers["Authorization"] = "Bearer " + d["access_token"]
    return c
def priya(): return login("priya@nimbuslabs.example", CREDS["admin"], "priya_totp.json")
