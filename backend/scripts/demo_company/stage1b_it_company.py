"""
A second, small company: Nexora Software Solutions (IT services, Bengaluru), 10 people.

  python -m scripts.demo_company.stage1b_it_company      the entity, site, shift, departments, holidays by API,
                                                       then the import sheets (checked, not imported)
  ... --import                                         also imports them by API (no browser step) and keeps
                                                       the login sheet as accounts/login_sheet_it_company.xlsx
Sheets go to FILES_DIR/import/it_company/ (and demo_uploads/ for the browser upload).
"""
import random
import shutil
from pathlib import Path

import sys

from scripts.demo_company.common import (FILES_DIR, folder, load_state, record, req, update_state, upload)
from scripts.demo_company.stage1_org_people import kinds, write_sheet

STAGE = "stage1b"
STAFF = "Staff (Basic 50 %, HRA, Special)"
SITE = "Bengaluru Office"
SHIFT = "General (Nexora)"
ENTITY = {"name": "Nexora IT", "legal_name": "Nexora Software Solutions Pvt. Ltd.", "country": "IN",
          "currency": "INR", "timezone": "Asia/Kolkata",
          "address": "3rd Floor, Prestige Tech Park, Outer Ring Road, Marathahalli, Bengaluru, Karnataka 560103",
          "registration": {"CIN": "U72200KA2021PTC145678", "PAN": "AAHCN7788K", "TAN": "BLRN09876E",
                           "GSTIN": "29AAHCN7788K1Z3", "PF establishment code": "KNBNG2045678000",
                           "Shops & Establishments licence": "BBMP/SE/2021/778899"},
          "rules": {"factory": False}}
DEPARTMENTS = [("Software Development", "SWD"), ("QA & Testing", "QAT"), ("Product & Design", "PDD"),
               ("Cloud & DevOps", "DVO")]
HOLIDAYS = [("2026-01-15", "Makara Sankranti"), ("2026-01-26", "Republic Day"), ("2026-03-19", "Ugadi"),
            ("2026-05-01", "May Day"), ("2026-08-15", "Independence Day"), ("2026-09-14", "Ganesh Chaturthi"),
            ("2026-10-02", "Gandhi Jayanti"), ("2026-10-20", "Vijayadashami"), ("2026-11-01", "Kannada Rajyotsava"),
            ("2026-11-09", "Deepavali"), ("2026-12-25", "Christmas")]
# code, name, gender, designation, department, manager, CTC a year (or stipend a month), joined, extra
PEOPLE = [
    ("N4001", "Aditya Rao", "male", "Delivery Head", "Software Development", None, 3200000, "2021-06-01", {"role": "manager"}),
    ("N4002", "Sneha Iyer", "female", "Tech Lead", "Software Development", "N4001", 2200000, "2021-09-15", {"role": "manager"}),
    ("N4003", "Rohit Sharma", "male", "Senior Software Engineer", "Software Development", "N4002", 1650000, "2022-03-07", {}),
    ("N4004", "Priya Nair", "female", "Software Engineer", "Software Development", "N4002", 1100000, "2023-07-10", {}),
    ("N4005", "Karthik Gowda", "male", "Software Engineer", "Software Development", "N4002", 950000, "2024-08-19", {"language": "en"}),
    ("N4006", "Ananya Bhat", "female", "QA Engineer", "QA & Testing", "N4001", 900000, "2023-01-16", {}),
    ("N4007", "Farhan Siddiqui", "male", "UI/UX Designer", "Product & Design", "N4001", 1200000, "2022-11-21", {}),
    ("N4008", "Vikram Hegde", "male", "DevOps Engineer", "Cloud & DevOps", "N4001", 1400000, "2022-05-02", {}),
    ("N4009", "Lakshmi Prasad", "female", "HR & Operations Executive", "HR & Admin", "N4001", 700000, "2023-04-03", {}),
    ("N4010", "Neha Kulkarni", "female", "Software Engineering Intern", "Software Development", "N4002", 25000, "2026-07-01",
     {"employment_type": "intern", "pay_basis": "stipend"}),
]
BANKS = [("HDFC Bank", "HDFC"), ("ICICI Bank", "ICIC"), ("Axis Bank", "UTIB"), ("Kotak Mahindra Bank", "KKBK"),
         ("State Bank of India", "SBIN")]
rnd = random.Random(4401)
state = load_state()


def _digits(n):
    return "".join(rnd.choice("0123456789") for _ in range(n))


def _pan(name):
    first, last = name.split()[0], name.split()[-1]
    return "".join(rnd.choice("ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(3)) + "P" + last[0].upper() + _digits(4) + rnd.choice("ABCDEFGHJKLMNPRSTUVWXYZ")


def setup():
    ents = req("GET", "/org/entities")
    ent = next((e for e in ents if e["name"] == ENTITY["name"]), None)
    ent = (req("PUT", f"/org/entities/{ent['id']}", json={k: ENTITY[k] for k in ("legal_name", "address", "registration", "rules")})
           if ent else req("POST", "/org/entities", json=ENTITY))
    div = next((d for d in ent.get("divisions", []) if d["name"] == "Delivery"), None) or \
        req("POST", f"/org/entities/{ent['id']}/divisions", json={"name": "Delivery", "code": "DLV"})
    locs = req("GET", "/locations")
    body = {"name": SITE, "timezone": "Asia/Kolkata", "entity_id": ent["id"], "state": "Karnataka", "latitude": 12.9592,
            "longitude": 77.6974, "radius_m": 200, "geofence_mode": "lenient", "geofence_applies_to": "both"}
    cur = next((l for l in locs if l["name"] == SITE), None)
    loc = req("PUT", f"/locations/{cur['id']}", json=body) if cur else req("POST", "/locations", json=body)
    deps = {d["name"]: d for d in req("GET", "/departments")["departments"]}
    for name, code in DEPARTMENTS:
        if name not in deps:
            deps[name] = req("POST", "/departments", json={"name": name, "code": code})
    have = {s["name"]: s for s in req("GET", "/shifts")}
    sh = have.get(SHIFT) or req("POST", "/shifts", json={
        "name": SHIFT, "start_time": "10:00", "end_time": "19:00", "grace_minutes": 15, "lunch_start": "13:30",
        "lunch_end": "14:30", "checkout_from": "18:00", "half_day_minutes": 240, "overtime_after_minutes": 540,
        "overtime_multiplier": 1.5, "holiday_ot_multiplier": 2.0, "weekly_offs": [5, 6], "entity_id": ent["id"],
        "is_default": True})
    hol = {(h["date"], h["location_id"]) for h in req("GET", "/holidays", params={"year": 2026})}
    for day, name in HOLIDAYS:
        if (day, loc["id"]) not in hol:
            req("POST", "/holidays", json={"date": day, "name": name, "location_id": loc["id"]})
    update_state(it_company={"entity": ent["id"], "division": div["id"], "site": loc["id"], "shift": sh["id"],
                             "departments": {n: deps[n]["id"] for n, _ in DEPARTMENTS}})
    record(STAGE, "IT company: entity, site, shift, departments, holidays", True,
           f"entity {ent['id']} {ent['legal_name']}; site {loc['id']} {SITE} (Karnataka); shift {sh['id']} 10:00-19:00 "
           f"Sat-Sun off; departments {', '.join(n for n, _ in DEPARTMENTS)}; {len(HOLIDAYS)} holidays")


def people_rows():
    rows = []
    for code, name, g, desig, dept, mgr, amount, joined, extra in PEOPLE:
        first, last = name.split()[0].lower(), name.split()[-1].lower()
        bank, ifsc = rnd.choice(BANKS)
        r = {"employee_code": code, "name": name, "email": f"{first}.{last}@nexora-soft.example",
             "phone": "+91" + rnd.choice("6789") + _digits(9), "role": extra.get("role", "employee"),
             "designation": desig, "department": dept, "site": SITE, "division": "Delivery", "manager_code": mgr or "",
             "shift": SHIFT, "employment_type": extra.get("employment_type", "full_time"), "join_date": joined,
             "nationality": "IN", "language": extra.get("language", "en"), "uan": "10" + _digits(10),
             "pf_number": f"KNBNG20456780000{code[-3:]}", "pan": _pan(name), "bank_name": bank,
             "bank_account": _digits(rnd.choice((11, 12, 14))), "bank_ifsc": f"{ifsc}0{_digits(6)}", "payment_mode": "bank"}
        if extra.get("pay_basis") == "stipend":
            r.update(pay_basis="stipend", monthly_salary=amount)
            r.pop("uan"), r.pop("pf_number")
        else:
            r.update(pay_basis="monthly", salary_structure=STAFF, ctc=amount)
        rows.append(r)
    return rows


def leave_rows():
    rows = []
    for code, *_rest in PEOPLE:
        intern = code == "N4010"
        for kind, total in (("earned", 0 if intern else 18), ("casual", 6 if intern else 12), ("sick", 6 if intern else 8)):
            if total:
                rows.append({"employee_code": code, "leave_type": kind, "year": 2026, "total_days": total,
                             "used_days": rnd.choice((0, 1, 2, 3, 4)) if kind != "earned" else rnd.choice((2, 4, 6, 8)),
                             "carried_days": rnd.choice((0, 3, 5)) if kind == "earned" else 0})
    return rows


def asset_rows():
    rows = []
    for i, (code, name, *_r) in enumerate(PEOPLE, 1):
        model = "Apple MacBook Pro 14 (M3)" if code in ("N4007", "N4002") else "Lenovo ThinkPad T14 Gen 4"
        rows.append({"tag": f"NX-LAP-{i:03d}", "category": "laptop", "name": model, "serial": f"NX{_digits(8)}",
                     "site": SITE, "purchase_date": "2025-04-10", "cost": 185000 if "MacBook" in model else 98000,
                     "supplier": "Rashi Peripherals", "invoice_no": f"RP/25-26/{4100 + i}", "warranty_end": "2028-04-09",
                     "condition": "good", "holder_code": code})
    for i, code in enumerate(("N4003", "N4007"), 1):
        rows.append({"tag": f"NX-MON-{i:03d}", "category": "monitor", "name": "Dell UltraSharp U2723QE 27\"",
                     "serial": f"CN0{_digits(9)}", "site": SITE, "purchase_date": "2025-06-02", "cost": 52000,
                     "supplier": "Rashi Peripherals", "invoice_no": f"RP/25-26/{4300 + i}", "condition": "good",
                     "holder_code": code})
    return rows


def sheets():
    out_dir = folder("import") / "it_company"
    out_dir.mkdir(parents=True, exist_ok=True)
    uploads = Path(r"c:\Users\Abhishek\Downloads\HRMS\demo_uploads")
    made = {}
    for kind, stem, rows, title in (("employees", "it_01_employees", people_rows(), "Employees"),
                                    ("leave_balances", "it_02_leave_balances", leave_rows(), "Leave balances"),
                                    ("assets", "it_03_assets", asset_rows(), "Assets")):
        path = write_sheet(kind, out_dir / f"{stem}.xlsx", rows, title)
        shutil.copy(path, uploads / path.name)
        made[kind] = (str(path), len(rows))
    v = req("POST", "/imports/employees/check", files={"file": (Path(made["employees"][0]).name,
                                                               open(made["employees"][0], "rb").read())})
    record(STAGE, "IT company import sheets", True, f"{ {k: n for k, (p, n) in made.items()} }; check: {str(v)[:300]}",
           files=[p for p, _ in made.values()])
    print(made)
    print("check:", str(v)[:600])
    return made


def imports(made):
    """The three sheets imported by API; the one-time login sheet kept for stage 2b."""
    for kind in ("employees", "leave_balances", "assets"):
        if kind == "assets" and "monitor" not in {c["name"].lower() for c in req("GET", "/assets/meta")["categories"]}:
            req("POST", "/assets/categories", json={"name": "Monitor", "prefix": "MON"})
        r = upload(f"/imports/{kind}", made[kind][0], {"mode": "valid_only"})
        record(STAGE, f"IT company import {kind}", r["skipped"] == 0,
               f"batch {r['batch_id']}: {r['created']} created, {r['updated']} updated, {r['skipped']} skipped"
               + (f"; errors {r['errors'][:5]}" if r["errors"] else ""))
        if kind == "employees":
            c = req("GET", f"/imports/batches/{r['batch_id']}/credentials.xlsx", raw=True)
            (folder("accounts") / "login_sheet_it_company.xlsx").write_bytes(c.content)


if __name__ == "__main__":
    setup()
    made = sheets()
    if "--import" in sys.argv:
        imports(made)
