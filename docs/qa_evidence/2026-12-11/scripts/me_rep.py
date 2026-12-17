import json
from me_lib import priya
c = priya()
for key in ("attendance_vs_paid","bank_vs_net","pf_esi_wages","headcount_vs_payslips","salary_variance","pending_fnf"):
    p = {"month": "2026-11", "only_differences": True} if key not in ("pending_fnf","salary_variance","headcount_vs_payslips") else ({} if key=="pending_fnf" else {"month":"2026-11"})
    r = c.post(f"/api/report-builder/builtin/{key}/preview", json={"params": p})
    if r.status_code != 200: print(key, r.status_code, r.text[:300]); continue
    d = r.json(); rows = d.get("rows", [])
    print(f"== {key}: {d.get('total', len(rows))} rows")
    for row in rows[:8]: print("  ", json.dumps(row)[:260])
for rid in (3, 4):
    r = c.get(f"/api/payroll/runs/{rid}.xlsx"); print("run xlsx", rid, r.status_code, len(r.content))
r = c.get("/api/payroll/inputs/register.xlsx", params={"year":2026,"month":11}); print("inputs register", r.status_code, len(r.content))
