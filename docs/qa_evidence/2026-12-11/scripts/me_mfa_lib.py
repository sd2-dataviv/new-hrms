import os, json, hmac, hashlib, struct, time, base64, re, subprocess
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import S
def totp(secret, t=None):
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    c = struct.pack(">Q", int((t or time.time()) // 30))
    h = hmac.new(key, c, hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o+4])[0] & 0x7fffffff) % 1_000_000:06d}"
