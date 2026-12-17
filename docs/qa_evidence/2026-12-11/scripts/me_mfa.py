import os, json, hmac, hashlib, struct, time, base64, re, subprocess
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import S
def totp(secret, t=None):
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    c = struct.pack(">Q", int((t or time.time()) // 30))
    h = hmac.new(key, c, hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o+4])[0] & 0x7fffffff) % 1_000_000:06d}"
su = S("suresh@nimbuslabs.example")
s, r = su.post("/api/security/mfa/setup/start", {})
secret = r.get("secret") or (re.search(r"secret=([A-Z2-7]+)", json.dumps(r)) or [None, None])[1]
print("setup start", s, "secret received", bool(secret), "keys", list(r)[:6])
s, r = su.post("/api/security/mfa/setup/confirm", {"code": totp(secret)})
print("confirm", s, json.dumps(r)[:150])
json.dump({"secret": secret}, open("suresh_totp.json", "w"))
s, r = su.post("/api/payouts/batches/1/approve", {"code": totp(secret), "method": "app"})
print("approve", s, json.dumps(r)[:300])
f = su.c.get("/api/payouts/batches/1/file")
print("bank file", f.status_code, f.headers.get("content-disposition"))
open("bank_nov.bin", "wb").write(f.content)
txt = f.content.decode("utf-8", "replace")
print(txt[:700])
print("lines in file:", len([l for l in txt.splitlines() if l.strip()]))
