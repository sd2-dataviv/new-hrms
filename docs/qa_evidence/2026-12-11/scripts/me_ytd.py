import os, io, json
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin
a = admin()
rows = ["employee_code,month,gross,basic,hra,pf,esi,pt,tds"] + [f"NL-0003,2026-{m:02d},224721.66,116666.66,0,3000,0,200,30000" for m in range(4, 11)]
csv = "\n".join(rows).encode()
r = a.c.post("/api/imports/ytd/check", files={"file": ("ytd.csv", csv, "text/csv")})
print("check", r.status_code, json.dumps(r.json())[:400])
r = a.c.post("/api/imports/ytd", files={"file": ("ytd.csv", csv, "text/csv")}, data={"mode": "all_or_nothing"})
print("import", r.status_code, json.dumps(r.json())[:300])
s, rec = a.post("/api/payroll/compute/20/11/2026")
x = rec.get("record", rec)
print("Rahul Nov TDS", x.get("tds"), "warnings", [w[:60] for w in rec.get("warnings", [])])
