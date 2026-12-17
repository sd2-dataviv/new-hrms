import json, io
from me_lib import priya
c = priya()
P = {"year": 2026, "month": 11}
r = c.get("/api/compliance/pf-ecr.txt", params=P); print("ECR", r.status_code); lines = r.text.splitlines(); print(len(lines)); print("\n".join(lines[:3]))
open("ecr_nov.txt","w").write(r.text)
r = c.get("/api/compliance/esic.xlsx", params=P); print("ESIC", r.status_code, r.headers.get("content-type"), len(r.content), r.text[:200] if r.status_code!=200 else "")
r = c.get("/api/compliance/registers.xlsx", params=P); print("registers", r.status_code, len(r.content))
r = c.get("/api/compliance/pt-summary.xlsx", params=P); print("pt", r.status_code, len(r.content), r.text[:200] if r.status_code!=200 else "")
r = c.get("/api/compliance/tds-return.xlsx", params={"year":2026,"quarter":3}); print("tds-return", r.status_code, r.text[:200] if r.status_code!=200 else len(r.content))
runs = c.get("/api/payroll/runs").json(); runs = runs if isinstance(runs, list) else runs.get("items", runs)
print("runs", [(x.get("id"), x.get("year"), x.get("month"), x.get("status")) for x in runs][:5])
ex = c.get("/api/exits/3").json(); print("exit", {k: ex.get(k) for k in ("status","last_day","stage","settlement_id","employee_name")})
r = c.post("/api/exits/3/settlement", json={}); print("FnF", r.status_code); d = r.json(); print(json.dumps(d, indent=1)[:2500])
