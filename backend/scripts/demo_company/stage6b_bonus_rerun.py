"""Stage 6b (5195): the statutory bonus run again after the 1 Dec fixes (month-by-month eligibility, the 26-day
ceiling for daily-rated workers, no trainees, no ESI on a bonus). Reopens off-cycle run 1, replaces its people
with the bonus register's eligible rows and computes it; finalises only with --finalise.

    .venv/Scripts/python -m scripts.demo_company.stage6b_bonus_rerun [--finalise]
"""
import sys

from scripts.demo_company.common import record
from scripts.demo_company.hr_session import hr_req

HR = 1           # the HR Head (2-step: code read by hr_session)
RUN = 1


def main(finalise: bool) -> None:
    run = hr_req(HR, "GET", f"/payroll/off-cycle/{RUN}")
    before = {r["employee_id"]: r for r in run.get("lines", [])}
    if run["status"] == "final":
        hr_req(HR, "POST", f"/payroll/off-cycle/{RUN}/reopen", json={"reason": "Bonus register fixed (1 Dec)"})
    reg = hr_req(HR, "GET", "/compliance/bonus", params={"fy": 2026})
    rows = [r for r in reg["rows"] if r["eligible"] and r["bonus"] > 0 and r.get("currency", "INR") == "INR"]
    run = hr_req(HR, "GET", f"/payroll/off-cycle/{RUN}")
    for r in run.get("lines", []):
        hr_req(HR, "DELETE", f"/payroll/off-cycle/{RUN}/people/{r['record_id'] if 'record_id' in r else r['id']}", raw=True)
    hr_req(HR, "POST", f"/payroll/off-cycle/{RUN}/people",
           json={"people": [{"employee_id": r["employee_id"], "amount": r["bonus"],
                             "label": f"Statutory bonus {r['percent']:g} % of {r['bonus_wages']:,.2f}"} for r in rows]})
    hr_req(HR, "POST", f"/payroll/off-cycle/{RUN}/compute")
    run = hr_req(HR, "GET", f"/payroll/off-cycle/{RUN}")
    recs = run.get("lines", [])
    esi = round(sum(float(r.get("esi") or 0) for r in recs), 2)
    gross = round(sum(float(r.get("gross") or 0) for r in recs), 2)
    net = round(sum(float(r.get("net") or 0) for r in recs), 2)
    added = sorted({r["employee_id"] for r in recs} - set(before))
    dropped = sorted(set(before) - {r["employee_id"] for r in recs})
    note = (f"{len(recs)} people (was {len(before)}), gross {gross:,.2f}, net {net:,.2f}, ESI {esi:,.2f}; "
            f"added {added}, dropped {dropped}")
    print(note)
    for r in recs:
        b = before.get(r["employee_id"])
        print(f"  {r.get('code') or r['employee_id']:>6} {r['name'][:22]:22} {float(r.get('gross') or 0):>10,.2f}"
              + (f"  (was {float(b.get('gross') or 0):,.2f})" if b else "  (new)"))
    if finalise:
        hr_req(HR, "POST", f"/payroll/off-cycle/{RUN}/finalise")
    record("stage6b", "statutory bonus run again", esi == 0 and len(recs) > 0, note + (" · finalised" if finalise else ""))


if __name__ == "__main__":
    main("--finalise" in sys.argv)
