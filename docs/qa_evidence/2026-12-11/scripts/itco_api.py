"""Small API client for the Nimbus Labs (IT startup) test on 5195."""
import json, os, sys, httpx

API = os.environ.get("ITCO_API", "http://127.0.0.1:8041")
HERE = os.path.dirname(os.path.abspath(__file__))
CREDS = json.load(open(os.path.join(HERE, "itco_creds.json")))
LOG = os.path.join(HERE, "itco_log.jsonl")


class S:
    def __init__(self, email, password=None, quiet=False):
        self.email = email
        self.c = httpx.Client(base_url=API, timeout=120)
        r = self.c.post("/api/auth/login", json={"email": email, "password": password or CREDS["common"]})
        if r.status_code != 200:
            raise RuntimeError(f"login {email}: {r.status_code} {r.text[:300]}")
        d = r.json()
        tok = d.get("access_token")
        if not tok:
            raise RuntimeError(f"login {email}: no token {str(d)[:300]}")
        self.c.headers["Authorization"] = f"Bearer {tok}"
        self.login = d
        self.quiet = quiet

    def _do(self, m, path, ok=(200, 201, 204), **kw):
        r = self.c.request(m, path, **kw)
        try:
            body = r.json()
        except Exception:
            body = r.text[:500]
        rec = {"who": self.email, "m": m, "path": path, "status": r.status_code}
        if r.status_code not in ok:
            rec["err"] = body if isinstance(body, (str, dict, list)) else str(body)
            if not self.quiet:
                print(f"  !! {self.email} {m} {path} -> {r.status_code}: {json.dumps(body)[:400]}")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str)[:2000] + "\n")
        return r.status_code, body

    def get(self, p, **kw): return self._do("GET", p, **kw)
    def post(self, p, j=None, **kw): return self._do("POST", p, json=j, **kw)
    def put(self, p, j=None, **kw): return self._do("PUT", p, json=j, **kw)
    def delete(self, p, **kw): return self._do("DELETE", p, **kw)


def admin():
    return S("priya@nimbuslabs.example", CREDS["admin"])
