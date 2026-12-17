import json
from me_lib import priya
c = priya()
bs = c.get("/api/payouts/batches").json(); bs = bs if isinstance(bs, list) else bs.get("items", [])
print([(b["id"], b["source"], b["status"], b.get("total") or b.get("amount")) for b in bs])
for b in bs:
    if b["status"] in ("approved", "file_ready", "ready"):
        r = c.post(f"/api/payouts/batches/{b['id']}/sent"); print("sent", b["id"], r.status_code, r.text[:150] if r.status_code>=300 else "")
    lines = c.get(f"/api/payouts/batches/{b['id']}").json().get("lines", [])
    failed = [{"line_id": l["id"], "reason": "Account closed"} for l in lines if l.get("name") == "Farhan Ali"]
    r = c.post(f"/api/payouts/batches/{b['id']}/paid", json={"failed": failed}); print("paid", b["id"], r.status_code, r.text[:300] if r.status_code>=300 else r.json().get("status"))
r = c.post("/api/report-builder/builtin/bank_vs_net/preview", json={"params": {"month": "2026-11", "only_differences": True}})
for row in r.json().get("rows", []): print("  ", row)
