"""
Tester accounts for a test round: per tester an employee, their manager and an HR person at Shreeji India
(Pune Plant), joining today, with a salary structure, bank details and 2026 leave. Run after stages 1, 1b, 2, 2b.

  .venv/Scripts/python -m scripts.demo_company.testers <how many> <logins.xlsx outside the repo>

Passwords are random and written only to that sheet. No API asks for a new one at the first sign-in, so then run:
  UPDATE employees SET must_change_password = true WHERE email LIKE 'tester%@shreeji-auto.example';
Safe to re-run: someone who already exists is left as they are (and not written to the sheet again).
"""
import secrets
import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook

from scripts.demo_company import stage1_data as D
from scripts.demo_company.common import ApiError, folder, load_state, record, req, upload
from scripts.demo_company.stage1_org_people import write_sheet

STAGE = "testers"
STAFF = "Staff (Basic 50 %, HRA, Special)"
# account, role, department, designation, division, CTC a year
ACCOUNTS = (("Employee", "employee", "Production", "Machine Operator", "Plant Operations", 420000),
            ("Manager", "manager", "Production", "Production Supervisor", "Plant Operations", 900000),
            ("HR", "admin", "HR & Admin", "HR Executive", "Corporate", 720000))
LEAVE = (("casual", 12), ("sick", 8), ("earned", 15))

state = load_state()


def by_code():
    return {e["employee_code"]: e for e in req("GET", "/employees", params={"include_inactive": "true"})
            if e.get("employee_code")}


def make(i, account, role, dept, desig, division, ctc, manager_id, have):
    code = f"T{i}{account[0]}"
    if code in have:
        return have[code], None
    pw = secrets.token_urlsafe(12)
    e = req("POST", "/employees", json={
        "name": f"Tester {i} {account}", "email": f"tester{i}.{account.lower()}@shreeji-auto.example",
        "password": pw, "role": role, "employee_code": code, "department": dept, "designation": desig,
        "location_id": state["sites"]["pune"], "division_id": state["divisions"][division],
        "reporting_manager_id": manager_id, "join_date": date.today().isoformat(), "nationality": "IN",
        "phone": "+9197" + D.digits(8), "employment_type": "full_time"})
    req("PUT", f"/salary/employees/{e['id']}/structure",
        json={"structure_id": state["structures"][STAFF], "from_month": date.today().strftime("%Y-%m"),
              "ctc_annual": ctc, "note": "Tester account"})
    req("PUT", f"/compliance/employees/{e['id']}/statutory",
        json={"uan": "10" + D.digits(10), "pan": D.pan(e["name"]), "bank_name": "HDFC Bank",
              "bank_account": D.digits(14), "bank_ifsc": "HDFC0" + D.digits(6), "payment_mode": "bank"})
    return e, pw


def main():
    n, out = int(sys.argv[1]), Path(sys.argv[2])
    have = by_code()
    plant_head, hr_head = have["P1001"]["id"], have["H2001"]["id"]
    made, leave = [], []
    for i in range(1, n + 1):
        mgr, mgr_pw = make(i, *ACCOUNTS[1], plant_head, have)
        emp, emp_pw = make(i, *ACCOUNTS[0], mgr["id"], have)
        hr, hr_pw = make(i, *ACCOUNTS[2], hr_head, have)
        for (account, *_r), e, pw in zip(ACCOUNTS, (emp, mgr, hr), (emp_pw, mgr_pw, hr_pw)):
            if pw:
                made.append((f"Tester {i}", account, e["name"], e["email"], e["employee_code"], pw))
                leave += [{"employee_code": e["employee_code"], "leave_type": k, "year": date.today().year,
                           "total_days": t, "used_days": 0, "carried_days": 0} for k, t in LEAVE]
    if leave:
        sheet = write_sheet("leave_balances", folder("import") / "testers_leave.xlsx", leave, "Leave balances")
        r = upload("/imports/leave_balances", sheet, {"mode": "valid_only"})
        record(STAGE, "tester leave balances", r["skipped"] == 0,
               f"{r['created']} created, {r['skipped']} skipped {r['errors'][:3]}")
    if made:
        wb = Workbook()
        ws = wb.active
        ws.title = "Tester logins"
        ws.append(["Tester", "Account", "Name", "Sign in with", "Employee code", "First password (changed at first sign-in)"])
        for row in made:
            ws.append(row)
        for col, w in zip("ABCDEF", (10, 10, 22, 42, 14, 40)):
            ws.column_dimensions[col].width = w
        out.parent.mkdir(parents=True, exist_ok=True)
        wb.save(out)
    record(STAGE, "tester accounts", True, f"{len(made)} made for {n} testers; logins in {out if made else '-'}")
    print(f"{len(made)} accounts made; sheet: {out if made else 'not written (nothing new)'}")


if __name__ == "__main__":
    try:
        main()
    except ApiError as err:
        record(STAGE, "tester accounts", False, str(err))
        raise
