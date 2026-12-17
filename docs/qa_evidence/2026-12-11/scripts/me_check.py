import json, subprocess
def q(sql):
    out = subprocess.run(["docker", "exec", "hrms-runs-db-1", "psql", "-U", "hr_user", "-d", "hr_manager", "-tAF", "|", "-c", sql],
                         capture_output=True, text=True).stdout.strip()
    return [l.split("|") for l in out.splitlines() if l]
cols = "e.id,e.name,e.pay_basis,r.paid_days,r.lop_days,r.days_in_month,r.gross_salary,r.basic_salary,r.employee_pf,r.esi,r.professional_tax,r.tds,r.lwf_employee,r.net_salary,r.late_deduction,r.deductions,r.loan_recovery,r.esi_wages,r.pf_wages"
nov = {int(x[0]): x for x in q(f"select {cols} from payroll_records r join employees e on e.id=r.employee_id where r.year=2026 and r.month=11 and r.run_kind='regular'")}
dec = {int(x[0]): x for x in q(f"select {cols} from payroll_records r join employees e on e.id=r.employee_id where r.year=2026 and r.month=12 and r.run_kind='regular'")}
plan = json.load(open("me_plan.json"))
EXP = {33: 29, 31: 28, 24: 20, plan["joiner"]: 15}
f = lambda v: float(v or 0)
fails = []
print(f"{'name':16} {'basis':8} paid lop  gross      pf     esi    pt    tds      net")
for eid, r in sorted(nov.items()):
    (_, name, basis, paid, lop, dim, gross, basic, pf, esi, pt, tds, lwf, net, late, ded, loan, esiw, pfw) = r
    paid, lop, gross, pf, esi, pt, tds, net = map(f, (paid, lop, gross, pf, esi, pt, tds, net))
    print(f"{name[:16]:16} {basis:8} {paid:4g} {lop:3g} {gross:10.2f} {pf:7.2f} {esi:6.2f} {pt:5.0f} {tds:8.2f} {net:10.2f}")
    exp = EXP.get(eid, 30)
    if f(r[1] and paid) != exp: fails.append(f"{name}: paid {paid} expected {exp}")
    if f(late): fails.append(f"{name}: late cut {late} in fixed pay")
    if eid in dec and f(dec[eid][3]) > 0 and eid not in EXP:
        full = f(dec[eid][6]) / f(dec[eid][3]) * f(dec[eid][5])
        if abs(full - gross) > 1: fails.append(f"{name}: gross {gross} vs December's full month {full:.2f}")
    elif eid in dec and eid in EXP and f(dec[eid][3]) > 0:
        full = f(dec[eid][6]) / f(dec[eid][3]) * f(dec[eid][5])
        if abs(full * exp / 30 - gross) > 1: fails.append(f"{name}: gross {gross} vs {full*exp/30:.2f} pro rata")
    want_net = gross - pf - esi - pt - tds - f(lwf) - f(loan) - f(ded)
    if abs(want_net - net) > 0.05: fails.append(f"{name}: net {net} != gross - statutory - other {want_net:.2f}")
    if basis == "monthly" and gross >= 25000 and pt != 200: fails.append(f"{name}: PT {pt} (Karnataka: 200 at >= 25,000)")
    if basis == "monthly" and gross < 25000 and pt != 0: fails.append(f"{name}: PT {pt} below 25,000")
    if basis == "stipend" and (pf or esi): fails.append(f"{name}: stipend with PF/ESI")
    if basis == "monthly" and abs(pf - round(0.12 * min(f(pfw), 25000), 2)) > 0.5: fails.append(f"{name}: PF {pf} vs 12% of min(PF wages {pfw}, 25,000)")
    if esi and f(esiw) * 30 / max(paid, 1) > 21000 + 1: fails.append(f"{name}: ESI {esi} on full ESI wages above 21,000")
print("\nCHECKS:", "all good" if not fails else "")
for x in fails: print(" -", x)
run = json.load(open("me_run.json"))
w = {}
for r in run["results"]:
    for x in r.get("warnings") or []:
        k = x.split(":")[0][:60]
        w.setdefault(k, []).append(r["name"])
print("\nWARNINGS:")
for k, v in w.items(): print(f" - {k} ({len(v)}): {', '.join(v[:4])}{'…' if len(v) > 4 else ''}")
