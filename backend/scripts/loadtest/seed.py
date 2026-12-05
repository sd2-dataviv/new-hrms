"""
Load test 34 L: fills a DISPOSABLE database with 5,000 people in 3 legal entities (India INR,
UAE AED, KSA SAR), 4 sites, 40 departments, salary structures (India monthly staff), one month
of camera / kiosk punches, leaves, expense claims and the usual open approvals.

Based on scripts/load_seed.py (go-live Stage 2). Every generated person's password: Load@12345.
Refuses to run unless LOAD_SEED_CONFIRM=yes, DEMO_MODE=true and fewer than 50 employees.

Run (from the repo root, against the hrms-load stack):
    docker cp backend/scripts/loadtest hrms-load-backend-1:/app/scripts/
    MSYS_NO_PATHCONV=1 docker exec -e LOAD_SEED_CONFIRM=yes -w /app hrms-load-backend-1         python scripts/loadtest/seed.py [--employees 5000] [--months 1]
Writes /app/scripts/loadtest/seed_out.json for measure.py.
"""
import argparse
import calendar
import json
import os
import random
import sys
import time as _time
from datetime import date, datetime, time, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from sqlalchemy import func, text  # noqa: E402

import app.models  # noqa: E402,F401  (registers every table)
from app.core.config import settings  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.agency import Agency  # noqa: E402
from app.models.asset import Asset, AssetCategory  # noqa: E402
from app.models.attendance import AttendanceLog, AttendancePunch  # noqa: E402
from app.models.compliance import EmployeeAllowance, EmployeeStatutory  # noqa: E402
from app.models.department import Department  # noqa: E402
from app.models.device import Camera  # noqa: E402
from app.models.document import Document  # noqa: E402
from app.models.employee import NO_EMAIL_DOMAIN, Employee  # noqa: E402
from app.models.expense import ExpenseClaim, ExpenseLine  # noqa: E402
from app.models.helpdesk import HelpCategory, HelpTicket  # noqa: E402
from app.models.holiday import Holiday  # noqa: E402
from app.models.leave import LEAVE_DEFAULTS, LeaveBalance, LeaveRequest  # noqa: E402
from app.models.location import Location  # noqa: E402
from app.models.notification import Notification  # noqa: E402
from app.models.org import (ENTITY_RULE_DEFAULTS, KSA_RULES, UAE_RULES, Division, HRScope, LegalEntity,  # noqa: E402
                            OvertimeApproval)
from app.models.salary import EmployeeStructure, SalaryStructure  # noqa: E402
from app.models.performance import ReviewCycle, ReviewForm, ReviewTemplate  # noqa: E402
from app.models.shift import Shift, ShiftAssignment  # noqa: E402
from app.models.timesheet import AttendanceCorrection  # noqa: E402
from app.services.attendance_punch import attendance_flags  # noqa: E402
from app.services.shift_service import policy_of  # noqa: E402

PASSWORD = "Load@12345"
CHUNK = 5000
R = random.Random(2026)

IN_FIRST = ("Aarav Vivaan Aditya Arjun Sai Reyansh Krishna Ishaan Rohan Rahul Amit Sunil Ravi Vijay Suresh Ramesh "
            "Manoj Deepak Sanjay Anil Pooja Priya Anita Sunita Kavita Neha Asha Lakshmi Meena Rekha Geeta Sita "
            "Ganesh Mahesh Prakash Dinesh Rajesh Mukesh Naveen Kiran Murugan Senthil Karthik Arun Bala Selvi "
            "Divya Revathi Saravanan Venkatesh").split()
IN_LAST = ("Kumar Sharma Patil Pawar Jadhav Shinde More Gaikwad Deshmukh Kulkarni Joshi Yadav Singh Verma Gupta "
           "Iyer Nair Reddy Rao Naidu Pillai Murugan Subramanian Krishnan Raman Chavan Kale Mane Thakur Mishra "
           "Pandey Tiwari Chauhan Bhosale Salunkhe").split()
GULF_FIRST = ("Mohammed Ahmed Ali Imran Asif Bilal Hassan Usman Rafiq Karim Abdul Shahid Rajan Anil Joseph Thomas "
              "Jomon Biju Ramesh Santosh Bikash Hari Ram Prem Jose Mark Paolo Rodel Arnel Ronaldo Khalid Saeed "
              "Omar Yousef Fatima Aisha Mariam").split()
GULF_LAST = ("Khan Hussain Rahman Islam Ahmed Iqbal Malik Mathew Varghese Thomas George Thapa Gurung Rai Shrestha "
             "Santos Reyes Cruz Garcia Al Mansoori Al Hammadi Al Ali Al Suwaidi").split()

DEPARTMENTS = ["Production - Line A", "Production - Line B", "Assembly", "Packaging", "Quality", "Maintenance",
               "Stores", "Logistics", "Dispatch", "Fabrication", "Welding", "Paint Shop", "Admin", "Finance",
               "Safety", "Production - Line C", "Production - Line D", "Machining", "CNC Shop", "Tool Room",
               "Press Shop", "Moulding", "Foundry", "Heat Treatment", "Electrical", "Utilities", "Inbound Stores",
               "Outbound Stores", "Planning", "Purchase", "Sales", "Customer Service", "IT", "Legal", "Security",
               "Housekeeping", "Canteen", "Training", "R&D", "Health Centre", "Transport", "Warehouse - Gulf",
               "Site Projects - KSA", "Commissioning", "Audit", "Projects", "Accounts Payable", "Payroll Ops",
               "Facilities", "Export", "Compliance", "Testing Lab"]
DEPARTMENTS = DEPARTMENTS[:37]     # + the seeded HR, Engineering, Design = 40
WORKER_DEPTS = ["Production - Line A", "Production - Line B", "Assembly", "Packaging", "Fabrication", "Welding",
                "Paint Shop", "Stores", "Dispatch", "Maintenance", "Production - Line C", "Production - Line D",
                "Machining", "CNC Shop", "Tool Room", "Press Shop", "Moulding", "Foundry", "Heat Treatment",
                "Electrical", "Utilities", "Inbound Stores", "Outbound Stores", "Housekeeping", "Canteen", "Transport",
                "Warehouse - Gulf", "Site Projects - KSA", "Security"]
STAFF_DEPTS = ["Quality", "Maintenance", "Logistics", "Admin", "Finance", "Safety", "Engineering", "Stores", "HR",
               "Planning", "Purchase", "Sales", "Customer Service", "IT", "Legal", "Training", "R&D", "Health Centre",
               "Commissioning", "Audit", "Projects", "Accounts Payable", "Payroll Ops", "Facilities", "Export",
               "Design"]
WORKER_JOBS = ["Machine Operator", "Helper", "Assembler", "Packer", "Welder", "Fitter", "Painter", "Loader",
               "Forklift Driver", "Electrician", "CNC Operator", "Line Feeder"]
STAFF_JOBS = ["Supervisor", "Quality Inspector", "Engineer", "Planner", "Accountant", "Storekeeper",
              "Safety Officer", "Executive", "Logistics Coordinator", "Admin Executive"]


def chunks(rows, n=CHUNK):
    for i in range(0, len(rows), n):
        yield rows[i:i + n]


def _default(col):
    d = col.default
    if d is None:
        return None
    if d.is_scalar:
        return d.arg
    if d.is_callable:
        return d.arg(None)
    return None


def bulk(conn, model, rows, label=None):
    """Core executemany in chunks. An executemany takes its columns from the first
    row, so every row gets the same keys: a missing one gets the column's Python default."""
    t = _time.time()
    if not rows:
        return
    keys = set().union(*(r.keys() for r in rows))
    cols = {c.name: c for c in model.__table__.columns}
    fill = {k: _default(cols[k]) for k in keys}
    for r in rows:
        if len(r) != len(keys):
            for k in keys:
                if k not in r:
                    r[k] = fill[k]
    for part in chunks(rows):
        conn.execute(model.__table__.insert(), part)
    if label:
        print(f"  {label}: {len(rows):,} rows in {_time.time() - t:.1f}s", flush=True)


def next_id(db, model):
    return (db.query(func.max(model.id)).scalar() or 0) + 1


def month_range(today: date, months: int):
    """The first day of the 6th full month back .. yesterday."""
    y, m = today.year, today.month
    for _ in range(months):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return date(y, m, 1), today - timedelta(days=1)


def guard(db):
    if os.environ.get("LOAD_SEED_CONFIRM") != "yes":
        sys.exit("Refusing: set LOAD_SEED_CONFIRM=yes (and only on a disposable test stack)")
    if not settings.DEMO_MODE:
        sys.exit("Refusing: DEMO_MODE is not true (this is not a test stack)")
    n = db.query(func.count(Employee.id)).scalar()
    if n >= 50:
        sys.exit(f"Refusing: the database already has {n} employees (load data already there, or real data)")


# ─────────────────────────────────────────────────────────────── the org

def build_org(db):
    india = db.query(LegalEntity).filter(LegalEntity.is_default == True).first()  # noqa: E712
    india.rules = {**ENTITY_RULE_DEFAULTS, "factory": True}
    india.registration = {**(india.registration or {}), "pf_code": "MHPUN0012345000", "esic_code": "31000123450001001"}
    uae = LegalEntity(name="Acme Gulf Industries FZE (UAE)", legal_name="Acme Gulf Industries FZE", country="AE",
                      currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6], payroll_pack="uae",
                      registration={"trade_licence": "JAFZA-12345"},
                      rules={**UAE_RULES, "wps_employer_id": "1234567890123", "wps_bank_routing_code": "123456789"},
                      is_default=False, is_active=True)
    ksa = LegalEntity(name="Acme Arabia Industrial Co. (KSA)", legal_name="Acme Arabia Industrial Co.", country="SA",
                      currency="SAR", timezone="Asia/Riyadh", weekend_days=[4, 5], payroll_pack="ksa",
                      registration={"cr_number": "2050123456", "mol_id": "7-1234567"},
                      rules=dict(KSA_RULES), is_default=False, is_active=True)
    db.add_all([uae, ksa])
    db.flush()
    divs = {}
    for ent, name in ((india, "Packaging"), (india, "Assembly"), (uae, "Fabrication"), (ksa, "Projects")):
        d = Division(entity_id=ent.id, name=name, code=name[:3].upper(), is_active=True)
        db.add(d)
        db.flush()
        divs[name] = d.id

    pune = db.query(Location).filter(Location.is_default == True).first()  # noqa: E712
    pune.name, pune.state, pune.entity_id = "Pune Plant", "Maharashtra", india.id
    pune.latitude, pune.longitude = 18.6298, 73.7997
    chennai = Location(name="Chennai Plant", timezone="Asia/Kolkata", entity_id=india.id, state="Tamil Nadu",
                       latitude=12.9165, longitude=80.1300, is_default=False, is_active=True)
    jafza = Location(name="Jebel Ali Plant", timezone="Asia/Dubai", entity_id=uae.id, state="Dubai",
                     latitude=24.9857, longitude=55.0927, is_default=False, is_active=True)
    dammam = Location(name="Dammam Plant", timezone="Asia/Riyadh", entity_id=ksa.id, state="Eastern Province",
                      latitude=26.4207, longitude=50.0888, is_default=False, is_active=True)
    db.add_all([chennai, jafza, dammam])
    db.flush()
    sites = [pune, chennai, jafza, dammam]

    depts = {d.name: d.id for d in db.query(Department).all()}
    for n in DEPARTMENTS:
        if n not in depts:
            d = Department(name=n, code=("D" + "".join(w[0] for w in n.split() if w[0].isalnum()))[:20] + str(len(depts)),
                           is_active=True)
            db.add(d)
            db.flush()
            depts[n] = d.id

    def shift(name, start, end, lunch, checkout, ot_after, offs, entity=None, default=False, grace=10, mult=2.0):
        s = Shift(name=name, start_time=start, end_time=end, grace_minutes=grace, lunch_start=lunch[0],
                  lunch_end=lunch[1], checkout_from=checkout, half_day_minutes=240, overtime_after_minutes=ot_after,
                  overtime_multiplier=mult, holiday_ot_multiplier=mult, auto_break_minutes=0, weekly_offs=offs,
                  is_default=default, entity_id=entity, is_active=True)
        db.add(s)
        db.flush()
        return s
    general = db.query(Shift).filter(Shift.is_default == True, Shift.entity_id.is_(None)).first()  # noqa: E712
    general.overtime_after_minutes = 570        # overtime counts from 30 min past the shift's end
    shifts = {
        "general": general,
        "morning": shift("Morning A (06:00)", time(6), time(14, 30), (time(10), time(11)), time(14), 540, [6], india.id),
        "evening": shift("Evening B (14:30)", time(14, 30), time(23), (time(18, 30), time(19, 30)), time(22, 30), 540,
                         [6], india.id),
        "night": shift("Night C (23:00)", time(23), time(7, 30), (time(3), time(4)), time(7), 540, [6], india.id),
        "uae": shift("UAE Day (07:00)", time(7), time(16), (time(12), time(13)), time(15, 30), 570, [4], uae.id,
                     default=True, grace=15, mult=1.25),
        "ksa": shift("KSA Day (07:00)", time(7), time(16), (time(12), time(13)), time(15, 30), 570, [4], ksa.id,
                     default=True, grace=15, mult=1.5),
    }

    agencies = []
    for name, shift_key in (("Sai Manpower Services", "morning"), ("Chennai Labour Contractors", "evening"),
                            ("Gulf Workforce Supply LLC", "uae"), ("Arabian Manpower Co.", "ksa")):
        a = Agency(name=name, contact_person="Contact", phone="+91 9800000000", default_shift_id=shifts[shift_key].id,
                   licence_no=f"CLRA/{len(agencies) + 1}/2025", licence_expiry=date(2027, 3, 31), is_active=True)
        db.add(a)
        db.flush()
        agencies.append(a)

    cams = {}
    for s in sites:
        short = s.name.split()[0].lower()
        for kind, direction in (("in", "entry"), ("out", "exit"), ("canteen", "both")):
            c = Camera(name=f"{s.name} {kind}", location_id=s.id, direction=direction,
                       model_camera_id=f"cam-{short}-{kind}", is_active=True, state="running")
            db.add(c)
            db.flush()
            cams[(s.id, kind)] = c
    db.commit()
    return india, uae, ksa, divs, sites, depts, shifts, agencies, cams


def build_holidays(db, sites, start, end):
    pune, chennai, jafza, dammam = sites
    rows = []
    for d, name, locs in ((date(2026, 5, 1), "Maharashtra Day", [pune]), (date(2026, 8, 15), "Independence Day", [pune, chennai]),
                          (date(2026, 9, 14), "Ganesh Chaturthi", [pune]), (date(2026, 10, 2), "Gandhi Jayanti", [pune, chennai]),
                          (date(2026, 10, 20), "Dussehra", [pune, chennai]), (date(2026, 11, 9), "Diwali", [pune, chennai]),
                          (date(2026, 1, 15), "Pongal", [chennai]), (date(2026, 5, 27), "Eid al-Adha", [jafza]),
                          (date(2026, 5, 28), "Eid al-Adha holiday", [jafza]), (date(2026, 6, 16), "Islamic New Year", [jafza]),
                          (date(2026, 8, 25), "Prophet's Birthday", [jafza]), (date(2026, 12, 2), "UAE National Day", [jafza]),
                          (date(2026, 2, 22), "Founding Day", [dammam]), (date(2026, 9, 23), "Saudi National Day", [dammam]),
                          (date(2026, 3, 20), "Eid al-Fitr", [dammam, jafza]), (date(2026, 5, 27), "Eid al-Adha", [dammam])):
        for loc in locs:
            rows.append(Holiday(date=d, name=name, location_id=loc.id))
    db.add_all(rows)
    db.commit()
    by_loc = {}
    for h in rows:
        by_loc.setdefault(h.location_id, set()).add(h.date)
    return by_loc


# ─────────────────────────────────────────────────────────────── people

def build_people(db, n, india, uae, divs, sites, depts, shifts, agencies, start):
    pune, chennai, jafza, dammam = sites
    pw = hash_password(PASSWORD)
    first_id = next_id(db, Employee)
    today = date.today()
    now = datetime.utcnow()
    site_of = [pune] * int(n * 0.32) + [chennai] * int(n * 0.24) + [jafza] * int(n * 0.24)
    site_of += [dammam] * (n - len(site_of))
    R.shuffle(site_of)
    # roles: HR 10, managers 5 %, staff 25 %, the rest shop floor
    n_hr, n_mgr = 10, int(n * 0.05)
    n_staff = int(n * 0.25)
    kinds = ["hr"] * n_hr + ["manager"] * n_mgr + ["staff"] * n_staff
    kinds += ["worker"] * (n - len(kinds))
    R.shuffle(kinds)
    people = []
    used_emails = set()
    codes = {pune.id: 0, chennai.id: 0, jafza.id: 0, dammam.id: 0}
    for i in range(n):
        eid = first_id + i
        site, kind = site_of[i], kinds[i]
        gulf = site in (jafza, dammam)
        ksa = site is dammam
        fn, ln = (R.choice(GULF_FIRST), R.choice(GULF_LAST)) if gulf else (R.choice(IN_FIRST), R.choice(IN_LAST))
        name = f"{fn} {ln}"
        codes[site.id] += 1
        prefix = {pune.id: "PUN", chennai.id: "CHE", jafza.id: "JAF", dammam.id: "DAM"}[site.id]
        code = f"{prefix}{codes[site.id]:05d}"
        worker = kind == "worker"
        if worker and R.random() < 0.7:
            email = f"{code.lower()}@{NO_EMAIL_DOMAIN}"
        else:
            base = f"{fn}.{ln}".lower().replace(" ", "")
            email = f"{base}{eid}@acme-load.example.com"
        used_emails.add(email)
        join = start - timedelta(days=R.randint(0, 5 * 365 - 200)) if R.random() < 0.9 else \
            start + timedelta(days=R.randint(0, (today - start).days - 10))
        p = dict(id=eid, name=name, email=email, hashed_password=pw, role="employee", is_active=True,
                 join_date=datetime.combine(join, time()), employee_code=code, location_id=site.id,
                 phone=(f"+966 5{R.randint(0, 9)}{R.randint(1000000, 9999999)}" if ksa else
                        f"+971 5{R.randint(0, 9)}{R.randint(1000000, 9999999)}" if gulf
                        else f"+91 9{R.randint(100000000, 999999999)}"),
                 employment_type="full_time", profile_complete=True, pay_basis="monthly", pay_rate=None,
                 nationality=(R.choice(["IN", "IN", "PK", "BD", "NP", "PH", "SA", "SA"]) if ksa else
                              R.choice(["IN", "IN", "IN", "PK", "BD", "NP", "PH", "AE"]) if gulf else "IN"),
                 date_of_birth=date(R.randint(1968, 2004), R.randint(1, 12), R.randint(1, 28)),
                 device_user_id=str(eid), employment_status="confirmed", created=None,
                 division_id=(divs["Projects"] if ksa else divs["Fabrication"] if gulf else R.choice([divs["Packaging"], divs["Assembly"]])),
                 _kind=kind, _site=site, _join=join)
        if kind == "hr":
            p.update(role="admin", designation="HR Executive", department="HR",
                     hr_role=R.choice([None, "full", "payroll", "assistant"]),
                     monthly_salary=(R.randint(8, 18) * 1000.0 if gulf else R.randint(35, 90) * 1000.0))
        elif kind == "manager":
            p.update(role="manager", designation=R.choice(["Production Manager", "Shift Supervisor", "Section Head",
                                                            "Plant Engineer", "Line Manager"]),
                     department=R.choice(WORKER_DEPTS + ["Quality", "Logistics"]),
                     monthly_salary=(R.randint(12, 30) * 1000.0 if gulf else R.randint(55, 160) * 1000.0),
                     skill_grade="highly_skilled")
        elif kind == "staff":
            p.update(designation=R.choice(STAFF_JOBS), department=R.choice(STAFF_DEPTS),
                     monthly_salary=(R.randint(4, 14) * 1000.0 if gulf else R.randint(18, 75) * 1000.0),
                     skill_grade=R.choice(["skilled", "highly_skilled"]))
        else:
            p.update(designation=R.choice(WORKER_JOBS), department=R.choice(WORKER_DEPTS),
                     skill_grade=R.choice(["unskilled", "semi_skilled", "semi_skilled", "skilled", "skilled",
                                           "highly_skilled"]), outdoor=R.random() < 0.1)
            if gulf:
                p.update(monthly_salary=float(R.randint(1500, 4000) if ksa else R.randint(1200, 3200)),
                         pay_basis="monthly")
                if R.random() < 0.3:
                    p.update(agency_id=agencies[3 if ksa else 2].id, employment_type="contract")
            else:
                r = R.random()
                if r < 0.55:
                    p.update(pay_basis="daily", pay_rate=float(R.randint(520, 950)), monthly_salary=0.0)
                elif r < 0.78:
                    p.update(pay_basis="hourly", pay_rate=float(R.randint(70, 130)), monthly_salary=0.0)
                elif r < 0.86:
                    p.update(pay_basis="piece", pay_rate=None, monthly_salary=float(R.randint(12, 16) * 1000))
                else:
                    p.update(pay_basis="monthly", monthly_salary=float(R.randint(13, 22) * 1000))
                if R.random() < 0.3:
                    p.update(agency_id=agencies[0 if site is pune else 1].id, employment_type="contract")
        p["department_id"] = depts.get(p["department"])
        people.append(p)

    # ~2 % leavers: left in the period (their attendance stops on the last working day)
    for p in R.sample([p for p in people if p["_kind"] in ("worker", "staff")], int(n * 0.02)):
        lwd = start + timedelta(days=R.randint(20, (today - start).days - 5))
        if lwd > p["_join"] + timedelta(days=10):
            p.update(is_active=False, last_working_day=lwd, employment_status="exited")

    # Reporting lines: per site, ~6 plant heads (managers) report to an HR/admin; the other managers to a
    # head; every worker / staff member to a manager of the same site (10-30 each)
    admin_id = db.query(Employee.id).filter(Employee.email == "admin@company.com").scalar()
    for site in sites:
        mgrs = [p for p in people if p["_site"] is site and p["_kind"] == "manager"]
        nh = min(6, max(1, len(mgrs) // 5))
        heads, rest = mgrs[:nh], mgrs[nh:]
        for h in heads:
            h["reporting_manager_id"] = admin_id
            h["designation"] = "Plant Head"
        for m in rest:
            m["reporting_manager_id"] = R.choice(heads)["id"]
        staff = [p for p in people if p["_site"] is site and p["_kind"] in ("worker", "staff", "hr")]
        R.shuffle(staff)
        # managers' team sizes 10-30, then the rest spread evenly
        pool, k = list(rest) or list(heads), 0
        sizes = {m["id"]: R.randint(10, 30) for m in pool}
        for m in pool:
            for _ in range(sizes[m["id"]]):
                if k < len(staff):
                    staff[k]["reporting_manager_id"] = m["id"]
                    k += 1
        while k < len(staff):
            staff[k]["reporting_manager_id"] = R.choice(pool)["id"]
            k += 1
    # one manager with exactly 30 direct reports (the Inbox measurement)
    counts = {}
    for p in people:
        counts.setdefault(p.get("reporting_manager_id"), []).append(p)
    m30 = next(p for p in people if p["_kind"] == "manager" and p["_site"] is pune
               and p["reporting_manager_id"] != admin_id)
    have = counts.get(m30["id"], [])
    donors = [p for p in people if p["_kind"] == "worker" and p["_site"] is pune and p.get("reporting_manager_id")
              not in (m30["id"],) and p["is_active"]]
    while len(have) < 30:
        d = donors.pop()
        d["reporting_manager_id"] = m30["id"]
        have.append(d)
    while len(have) > 30:
        p = have.pop()
        p["reporting_manager_id"] = R.choice([x for x in people if x["_kind"] == "manager" and x is not m30
                                               and x["reporting_manager_id"] != admin_id])["id"]
    m30["email"] = "manager30@acme-load.example.com"
    return people, m30


def insert_people(conn, people):
    cols = [c.name for c in Employee.__table__.columns]
    rows = []
    for p in people:
        r = {k: v for k, v in p.items() if k in cols}
        r.setdefault("reporting_manager_id", None)
        rows.append(r)
    # managers first is unnecessary: no FK check problem since ids are explicit and inserted in one statement batch
    # order, but reporting_manager_id may point forward: defer by inserting without it, then update
    mgr = {r["id"]: r.pop("reporting_manager_id") for r in rows}
    for r in rows:
        r["reporting_manager_id"] = None
    bulk(conn, Employee, rows, "employees")
    conn.execute(text("CREATE TEMP TABLE _rm (id int, m int)"))
    conn.execute(text("INSERT INTO _rm VALUES (:id, :m)"), [{"id": k, "m": v} for k, v in mgr.items() if v])
    conn.execute(text("UPDATE employees e SET reporting_manager_id = _rm.m FROM _rm WHERE _rm.id = e.id"))
    conn.execute(text("DROP TABLE _rm"))


# ─────────────────────────────────────────────────────────────── per-person rows

def build_person_rows(conn, people, shifts, sites, start):
    pune, chennai, jafza, dammam = sites
    asg, stat, allow = [], [], []
    shift_of = {}
    now = datetime.utcnow()
    banks = ["State Bank of India", "HDFC Bank", "ICICI Bank", "Bank of Baroda", "Canara Bank"]
    for p in people:
        site, kind = p["_site"], p["_kind"]
        if site in (jafza, dammam):
            key = "uae" if site is jafza else "ksa"      # the entity's default shift
        elif kind == "worker":
            key = R.choices(["morning", "evening", "night", "general"], [40, 30, 20, 10])[0]
        else:
            key = "general" if R.random() < 0.85 else "morning"
        shift_of[p["id"]] = shifts[key]
        if key not in ("general", "uae", "ksa"):
            asg.append(dict(employee_id=p["id"], shift_id=shifts[key].id,
                            start_date=min(p["_join"], start - timedelta(days=30)), end_date=None))
        if site is dammam:
            stat.append(dict(employee_id=p["id"], wps_person_id=f"2{R.randint(10**8, 10**9 - 1)}",
                             iban=f"SA0380000000{R.randint(10**11, 10**12 - 1)}", bank_name="Al Rajhi Bank",
                             payment_mode="bank", updated_at=now))
        elif site is jafza:
            stat.append(dict(employee_id=p["id"], wps_person_id=f"{R.randint(10**13, 10**14 - 1)}",
                             iban=f"AE07033{R.randint(10**15, 10**16 - 1)}", bank_name="Emirates NBD", bank_routing_code="302620122",
                             payment_mode="bank", updated_at=now))
        if site in (jafza, dammam):
            basic = p.get("monthly_salary") or 0
            allow.append(dict(employee_id=p["id"], kind="housing", amount=round(basic * 0.25, 0),
                              effective_from=date(2024, 1, 1)))
            if kind != "worker":
                allow.append(dict(employee_id=p["id"], kind="transport", amount=300.0, effective_from=date(2024, 1, 1)))
        else:
            agency = bool(p.get("agency_id"))
            stat.append(dict(employee_id=p["id"],
                             uan=None if agency else f"10{R.randint(10**9, 10**10 - 1)}",
                             pf_number=None if agency else f"MH/PUN/12345/{p['id']}",
                             esic_ip=None if agency or kind not in ("worker",) else f"{R.randint(10**9, 10**10 - 1)}",
                             pan=f"ABCPK{R.randint(1000, 9999)}L" if kind != "worker" else None,
                             bank_name=R.choice(banks), bank_account=str(R.randint(10**10, 10**12)),
                             bank_ifsc=f"SBIN000{R.randint(1000, 9999)}",
                             payment_mode="bank" if R.random() < 0.95 else "cash", updated_at=now))
    bulk(conn, ShiftAssignment, asg, "shift assignments")
    bulk(conn, EmployeeStatutory, stat, "statutory / bank rows")
    bulk(conn, EmployeeAllowance, allow, "Gulf allowances")
    return shift_of


def working_days(policy, holidays, d0, d1):
    d = d0
    while d <= d1:
        if not policy.is_off(d) and d not in holidays:
            yield d
        d += timedelta(days=1)


def build_leaves(conn, people, shift_of, policies, holidays_by_loc, start, end):
    """~6 requests a person over the period (mostly approved), balances for the year, and 300 open ones."""
    rows, on_leave = [], {}
    bal = {}
    year = end.year
    today = date.today()
    for p in people:
        pol = policies[shift_of[p["id"]].id]
        hol = holidays_by_loc.get(p["location_id"], set())
        first = max(start, p["_join"])
        last = min(end, p.get("last_working_day") or end)
        days = list(working_days(pol, hol, first, last))
        if len(days) < 10:
            continue
        left = {t: float(LEAVE_DEFAULTS[t]) for t in ("sick", "casual", "earned")}
        taken = set()
        for _ in range(max(0, int(R.gauss(6, 1.5) * len(days) / 130 + R.random()))):
            d0 = R.choice(days)
            length = R.choices([1, 2, 3, 4, 5], [70, 18, 7, 3, 2])[0]
            idx = days.index(d0)
            span = days[idx:idx + length]
            if any(d in taken for d in span):
                continue
            t = R.choices(["casual", "sick", "earned"], [45, 30, 25])[0]
            half = "first" if (length == 1 and R.random() < 0.1) else None
            n = 0.5 if half else float(len(span))
            status = R.choices(["approved", "rejected"], [94, 6])[0]
            lop = 0.0
            if status == "approved":
                if left[t] >= n:
                    left[t] -= n
                else:
                    lop = n - max(0.0, left[t])
                    left[t] = max(0.0, left[t] - n)
                if not half:
                    for d in span:
                        taken.add(d)
            created = datetime.combine(span[0] - timedelta(days=R.randint(1, 10)), time(R.randint(8, 18), R.randint(0, 59)))
            rows.append(dict(employee_id=p["id"], leave_type=t, start_date=span[0], end_date=span[-1],
                             days_requested=n, half_day=half, is_lop=lop > 0, lop_days=lop, status=status,
                             reason=R.choice(["Family function", "Fever", "Personal work", "Native place visit",
                                              "Medical appointment", "Child unwell"]),
                             approved_by=p.get("reporting_manager_id"), created_at=created))
        on_leave[p["id"]] = taken
        for t in ("sick", "casual", "earned"):
            bal[(p["id"], t)] = float(LEAVE_DEFAULTS[t]) - left[t]
    # 300 open requests (250 with the manager, 50 waiting for HR), from now on
    actives = [p for p in people if p["is_active"] and p["_kind"] != "hr"]
    for i, p in enumerate(R.sample(actives, min(300, len(actives)))):
        d0 = today + timedelta(days=R.randint(1, 30))
        length = R.choice([1, 1, 1, 2, 3])
        rows.append(dict(employee_id=p["id"], leave_type=R.choice(["casual", "sick", "earned"]), start_date=d0,
                         end_date=d0 + timedelta(days=length - 1), days_requested=float(length), is_lop=False,
                         lop_days=0.0, status="pending" if i < 250 else "pending_hr", reason="Personal work",
                         manager_approved_by=p.get("reporting_manager_id") if i >= 250 else None,
                         manager_approved_at=datetime.utcnow() - timedelta(hours=10) if i >= 250 else None,
                         created_at=datetime.utcnow() - timedelta(hours=R.randint(1, 120))))
    bulk(conn, LeaveRequest, rows, "leave requests")
    brows = []
    for p in people:
        for t in ("sick", "casual", "earned"):
            brows.append(dict(employee_id=p["id"], leave_type=t, year=year, total_days=float(LEAVE_DEFAULTS[t]),
                              used_days=bal.get((p["id"], t), 0.0), lop_days=0.0, carried_days=0.0))
    bulk(conn, LeaveBalance, brows, "leave balances")
    return on_leave


# ─────────────────────────────────────────────────────────────── attendance

def build_attendance(conn, people, shift_of, policies, holidays_by_loc, on_leave, cams, sites, start, end,
                     punch_share, first_log_id, first_punch_id, india_id):
    """One AttendanceLog per day worked, and its punches (camera sightings for most, biometric in/out
    for some). ~90 % of working days present."""
    pune, chennai, jafza, dammam = sites
    logs, punches, ot_rows = [], [], []
    log_id, punch_id = first_log_id, first_punch_id
    n_logs = n_punches = 0
    per_day = {}
    t0 = _time.time()

    def flush(final=False):
        nonlocal logs, punches
        if len(logs) >= 20000 or final:
            bulk(conn, AttendanceLog, logs)
            bulk(conn, AttendancePunch, punches)
            logs, punches = [], []

    for p in people:
        sh = shift_of[p["id"]]
        pol = policies[sh.id]
        hol = holidays_by_loc.get(p["location_id"], set())
        leave = on_leave.get(p["id"], set())
        first = max(start, p["_join"])
        last = min(end, p.get("last_working_day") or end)
        biometric = R.random() < 0.15
        worker = p["_kind"] == "worker"
        india = p["_site"] in (pune, chennai)
        d = first
        while d <= last:
            off = pol.is_off(d)
            holiday = d in hol
            if d in leave:
                d += timedelta(days=1)
                continue
            if off or holiday:
                works = worker and R.random() < (0.04 if off else 0.10)
            else:
                works = R.random() < 0.93
            if not works:
                d += timedelta(days=1)
                continue
            start_dt = datetime.combine(d, pol.start)
            end_dt = pol.ends_at(d)
            r = R.random()
            if r < 0.08:
                cin = start_dt + timedelta(minutes=pol.grace_minutes + R.randint(1, 75))
            else:
                cin = start_dt + timedelta(minutes=max(-35, min(pol.grace_minutes, int(R.gauss(-8, 7)))))
            cin = cin.replace(second=R.randint(0, 59))
            r2 = R.random()
            if r2 < 0.025:
                cout = cin + timedelta(minutes=R.randint(150, 235))            # half day
            elif r2 < 0.035:
                cout = None                                                     # forgot / not seen leaving
            else:
                extra = R.randint(60, 180) if R.random() < (0.14 if worker else 0.05) else R.randint(-5, 20)
                cout = end_dt + timedelta(minutes=extra, seconds=R.randint(0, 59))
            lunch = None
            if not biometric and R.random() < 0.2:
                lunch = pol.at(d, pol.lunch_start) + timedelta(minutes=R.randint(0, 55))
                if lunch <= cin or (cout and lunch >= cout):
                    lunch = None
            worked = None
            if biometric and cout:
                worked = max(0, int((cout - cin).total_seconds() // 60))
            is_late, is_half, ot, is_weekend = attendance_flags(d, cin, cout, None, holiday, pol, worked_minutes=worked)
            logs.append(dict(id=log_id, employee_id=p["id"], date=d, login_time=cin, lunch_time=lunch,
                             logout_time=cout, active_minutes=0, idle_minutes=0, apps_used=None, is_late=is_late,
                             is_half_day=is_half, overtime_minutes=ot, is_weekend=is_weekend, is_holiday=holiday,
                             worked_minutes=worked))
            per_day[d] = per_day.get(d, 0) + 1
            if ot >= 30 and india and R.random() < 0.8:
                ot_rows.append(dict(employee_id=p["id"], date=d, hours=round(ot / 30) / 2 or 0.5, reason="Production target",
                                    status="approved", requested_by=p.get("reporting_manager_id"),
                                    decided_by=p.get("reporting_manager_id"),
                                    decided_at=datetime.combine(d, time(12)), created_at=datetime.combine(d, time(9))))
            if R.random() < punch_share:
                site_id = p["location_id"]
                created = cin - timedelta(hours=5)
                if biometric:
                    marks = [("in", cin, None)] + ([("out", cout, None)] if cout else [])
                    src = "kiosk"
                else:
                    marks = [("sighting", cin, cams[(site_id, "in")])]
                    if lunch:
                        marks.append(("sighting", lunch, cams[(site_id, "canteen")]))
                    if cout:
                        marks.append(("sighting", cout, cams[(site_id, "out")]))
                    src = "camera"
                for kind, at, cam in marks:
                    punches.append(dict(id=punch_id, employee_id=p["id"], log_id=log_id, punched_at=at, kind=kind,
                                        source=src, location_id=site_id, face_score=round(R.uniform(0.82, 0.99), 3)
                                        if cam else None, flagged=False, offline=False,
                                        camera_id=cam.id if cam else None, device_id=cam.name if cam else "Gate kiosk",
                                        created_at=created))
                    punch_id += 1
                    n_punches += 1
            log_id += 1
            n_logs += 1
            flush()
            d += timedelta(days=1)
    flush(final=True)
    print(f"  attendance: {n_logs:,} logs, {n_punches:,} punches in {_time.time() - t0:.0f}s", flush=True)
    bulk(conn, OvertimeApproval, ot_rows, "approved overtime")
    busiest = max(per_day.items(), key=lambda kv: kv[1])[0] if per_day else None
    return n_logs, n_punches, busiest


# ─────────────────────────────────────────────────────────────── approvals and the rest

def build_open_items(conn, db, people, start, end):
    today = date.today()
    now = datetime.utcnow()
    actives = [p for p in people if p["is_active"] and p["_kind"] != "hr"]
    # 250 pending overtime approvals (this week / next)
    ot = [dict(employee_id=p["id"], date=today + timedelta(days=R.randint(-6, 7)), hours=R.choice([1.0, 2.0, 3.0]),
               reason="Urgent dispatch", status="pending", requested_by=p["id"],
               created_at=now - timedelta(hours=R.randint(1, 96)))
          for p in (lambda w: R.sample(w, min(250, len(w))))([p for p in actives if p["_kind"] == "worker"])]
    bulk(conn, OvertimeApproval, ot, "pending overtime approvals")
    # attendance corrections: 250 pending + 600 decided
    corr = []
    for i, p in enumerate(R.sample(actives, min(850, len(actives)))):
        d = end - timedelta(days=R.randint(0, 14 if i < 250 else 150))
        corr.append(dict(employee_id=p["id"], date=d, login_time=time(9, R.randint(0, 20)), lunch_time=None,
                         logout_time=time(18, R.randint(0, 40)), reason="Camera did not see me at the gate",
                         original={"login_time": None, "lunch_time": None, "logout_time": "18:05"},
                         status="pending" if i < 250 else R.choice(["approved", "approved", "rejected"]),
                         decided_by=None if i < 250 else p.get("reporting_manager_id"),
                         decided_at=None if i < 250 else datetime.combine(d + timedelta(days=1), time(11)),
                         created_at=now - timedelta(hours=R.randint(2, 200)) if i < 250
                         else datetime.combine(d, time(20))))
    bulk(conn, AttendanceCorrection, corr, "attendance corrections")

    # expense claims: 150 submitted (manager) + 50 pending_hr + 1,000 decided, 1-3 lines each
    claimants = [p for p in actives if p["_kind"] in ("staff", "manager")]
    claim_id = next_id(db, ExpenseClaim)
    claims, lines = [], []
    statuses = ["submitted"] * 150 + ["pending_hr"] * 50 + R.choices(["paid", "approved", "rejected", "draft"],
                                                                       [60, 20, 10, 10], k=1000)
    for st in statuses:
        p = R.choice(claimants)
        cur = {"Asia/Dubai": "AED", "Asia/Riyadh": "SAR"}.get(p["_site"].timezone, "INR")
        d = (end - timedelta(days=R.randint(0, 25))) if st in ("submitted", "pending_hr") else \
            start + timedelta(days=R.randint(0, (end - start).days))
        n = R.randint(1, 3)
        total = 0.0
        for _ in range(n):
            amt = float(R.randint(150, 4500) if cur == "INR" else R.randint(20, 400))
            total += amt
            lines.append(dict(claim_id=claim_id, date=d, category=R.choice(["travel", "local_conveyance", "food",
                                                                              "lodging", "mobile_internet"]),
                              description="Vendor visit", merchant="Local vendor", amount=amt, currency=cur, rate=1.0,
                              base_amount=amt, approved_amount=amt if st in ("paid", "approved") else None,
                              created_at=datetime.combine(d, time(19))))
        sub = datetime.combine(d, time(20)) if st != "draft" else None
        if st in ("submitted", "pending_hr"):
            sub = now - timedelta(hours=R.randint(2, 150))
        claims.append(dict(id=claim_id, employee_id=p["id"], title=f"Expenses {d:%d %b}", currency=cur, status=st,
                           total=total, approved_total=total if st in ("paid", "approved") else None,
                           advance_offset=0.0, payable=total if st in ("paid", "approved") else None, flags=[],
                           submitted_at=sub, manager_id=p.get("reporting_manager_id"),
                           manager_by=p.get("reporting_manager_id") if st not in ("submitted", "draft") else None,
                           manager_at=(sub + timedelta(hours=5)) if sub and st not in ("submitted",) else None,
                           paid_at=datetime.combine(d + timedelta(days=20), time(10)) if st == "paid" else None,
                           created_at=datetime.combine(d, time(19)), updated_at=datetime.combine(d, time(19))))
        claim_id += 1
    bulk(conn, ExpenseClaim, claims, "expense claims")
    bulk(conn, ExpenseLine, lines, "expense lines")


def build_misc(conn, db, people, sites, start, end):
    from app.services import assets as asset_svc, helpdesk as help_svc, performance as perf_svc
    help_svc.ensure_defaults(db)
    asset_svc.ensure_defaults(db)
    perf_svc.ensure_defaults(db)
    now = datetime.utcnow()
    actives = [p for p in people if p["is_active"]]
    hr_ids = [p["id"] for p in people if p["_kind"] == "hr"]

    cats = db.query(HelpCategory).all()
    tickets = []
    for i in range(1000):
        p = R.choice(actives)
        st = R.choices(["open", "in_progress", "waiting", "resolved", "closed"], [15, 10, 5, 35, 35])[0]
        created = datetime.combine(start + timedelta(days=R.randint(0, (end - start).days)), time(R.randint(8, 18)))
        if st in ("open", "in_progress", "waiting"):
            created = now - timedelta(hours=R.randint(1, 300))
        tickets.append(dict(number=f"HD-{created.year}-{i + 1:05d}", employee_id=p["id"], category_id=R.choice(cats).id,
                            location_id=p["location_id"], subject=R.choice(["Salary slip not received", "PF balance query",
                                                                            "Uniform size change", "Leave balance wrong",
                                                                            "Canteen card not working"]),
                            description="Please help.", priority=R.choice(["normal"] * 9 + ["urgent"]), status=st,
                            assignee_id=R.choice(hr_ids) if st != "open" else None, anonymous=False,
                            response_due=created + timedelta(hours=8), resolution_due=created + timedelta(days=3),
                            response_breached=False, resolution_breached=False, reopened=0,
                            resolved_at=created + timedelta(days=1) if st in ("resolved", "closed") else None,
                            closed_at=created + timedelta(days=4) if st == "closed" else None,
                            created_at=created, updated_at=created))
    bulk(conn, HelpTicket, tickets, "helpdesk tickets")

    acats = {c.prefix: c for c in db.query(AssetCategory).all()}
    assets = []
    n = 0
    for p in actives:
        kinds = ["UNI", "ACC"] if p["_kind"] == "worker" else ["LAP", "PHN", "ACC"]
        for pre in kinds:
            if R.random() < (0.35 if pre in ("UNI", "ACC") else 0.6):
                n += 1
                assets.append(dict(tag=f"{pre}-{n:05d}", category_id=acats[pre].id, name=acats[pre].name,
                                   serial=f"SN{n:07d}", location_id=p["location_id"], purchase_date=date(2025, 4, 1),
                                   cost=float(R.randint(500, 80000)), currency={"Asia/Dubai": "AED", "Asia/Riyadh": "SAR"}.get(p["_site"].timezone, "INR"),
                                   status="assigned", condition="good", holder_id=p["id"],
                                   assigned_at=now - timedelta(days=R.randint(10, 400)), created_at=now, updated_at=now))
    for i in range(500):
        n += 1
        pre = R.choice(["LAP", "TOL", "PHN"])
        assets.append(dict(tag=f"{pre}-{n:05d}", category_id=acats[pre].id, name=acats[pre].name, serial=f"SN{n:07d}",
                           location_id=R.choice(sites).id, currency="INR", status="in_stock", condition="new",
                           created_at=now, updated_at=now))
    bulk(conn, Asset, assets, "assets")

    docs = []
    for p in actives:
        if p["_kind"] != "worker" or R.random() < 0.3:
            docs.append(dict(employee_id=p["id"], document_type="offer_letter", filename=f"offer_{p['id']}.pdf",
                             file_path=f"stored_documents/load/offer_{p['id']}.pdf", status="published",
                             published_at=datetime.combine(p["_join"], time(10)), version=1, download_count=0,
                             is_confidential=False, created_at=datetime.combine(p["_join"], time(10)),
                             html_content="<p>Offer letter</p>"))
    bulk(conn, Document, docs, "documents")

    # a released review cycle (Phase 15 B) for staff + some workers
    staff_t = db.query(ReviewTemplate).filter(ReviewTemplate.kind == "staff").first()
    worker_t = db.query(ReviewTemplate).filter(ReviewTemplate.kind == "worker").first()
    cyc = ReviewCycle(name="Annual review 2025-26", period_start=date(2025, 4, 1), period_end=date(2026, 3, 31),
                      template_id=staff_t.id, worker_template_id=worker_t.id, entity_ids=[], location_ids=[],
                      department_ids=[], worker_type="all", self_review=True, manager_due=date(2026, 5, 15),
                      status="released", launched_at=datetime(2026, 4, 5), released_at=datetime(2026, 6, 1))
    db.add(cyc)
    db.commit()
    forms = []
    for p in actives:
        if p["_join"] > date(2026, 3, 1) or (p["_kind"] == "worker" and R.random() < 0.7):
            continue
        rating = R.choices([1, 2, 3, 4, 5], [3, 12, 50, 28, 7])[0]
        w = p["_kind"] == "worker"
        forms.append(dict(cycle_id=cyc.id, employee_id=p["id"], template_id=(worker_t if w else staff_t).id,
                          manager_id=p.get("reporting_manager_id"), worker=w,
                          status=R.choice(["released", "acknowledged"]), overall_score=float(rating),
                          proposed_rating=rating, calibrated_rating=rating, final_rating=rating,
                          manager_submitted_at=datetime(2026, 5, 10), released_at=datetime(2026, 6, 1),
                          disagreed=False, created_at=datetime(2026, 4, 5), updated_at=datetime(2026, 6, 1)))
    bulk(conn, ReviewForm, forms, "review forms")

    notes = []
    for p in R.sample(actives, min(len(actives), 4000)):
        for _ in range(R.randint(2, 12)):
            notes.append(dict(employee_id=p["id"], title=R.choice(["Leave approved", "Payslip ready",
                                                                  "Shift changed", "Policy to read"]),
                              message="", category=R.choice(["leave", "payroll", "attendance", "general"]),
                              is_read=R.random() < 0.7, created_at=now - timedelta(days=R.randint(0, 150))))
    bulk(conn, Notification, notes, "notifications")


def build_structures(conn, db, people, sites):
    """India monthly people on a salary structure from April: staff template for staff, factory for workers."""
    from app.services import salary_structure as ss
    ss.ensure_starters(db)
    by_name = {s.name: s.id for s in db.query(SalaryStructure).all()}
    staff_t = next(v for k, v in by_name.items() if k.startswith("Staff"))
    worker_t = next(v for k, v in by_name.items() if k.startswith("Factory"))
    india_sites = {sites[0].id, sites[1].id}
    rows = [dict(employee_id=p["id"], structure_id=worker_t if p["_kind"] == "worker" else staff_t, from_year=2026,
                 from_month=4, overrides={}, created_at=datetime.utcnow())
            for p in people if p["location_id"] in india_sites and p.get("pay_basis") == "monthly"
            and (p.get("monthly_salary") or 0) > 0]
    bulk(conn, EmployeeStructure, rows, "salary structure assignments")


def fix_sequences(conn):
    for (table,) in conn.execute(text("SELECT table_name FROM information_schema.columns WHERE table_schema='public' "
                                      "AND column_name='id' AND column_default LIKE 'nextval%'")).all():
        conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                          f"COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--employees", type=int, default=5000)
    ap.add_argument("--months", type=int, default=1)
    ap.add_argument("--punch-share", type=float, default=1.0, help="share of days with punch rows (logs are complete)")
    args = ap.parse_args()
    t_all = _time.time()
    db = SessionLocal(expire_on_commit=False)
    guard(db)
    today = date.today()
    start, end = month_range(today, args.months)
    print(f"Load seed: {args.employees:,} employees, {start} .. {end}", flush=True)

    india, uae, ksa, divs, sites, depts, shifts, agencies, cams = build_org(db)
    holidays_by_loc = build_holidays(db, sites, start, end)
    people, m30 = build_people(db, args.employees, india, uae, divs, sites, depts, shifts, agencies, start)
    policies = {s.id: policy_of(s) for s in db.query(Shift).all()}
    first_log = next_id(db, AttendanceLog)
    first_punch = next_id(db, AttendancePunch)
    db.close()

    with engine.begin() as conn:
        insert_people(conn, people)
        # one HR user scoped to the UAE entity (the rest are Group HR)
        for site, ent in ((sites[2], uae), (sites[3], ksa)):
            scoped = next((p for p in people if p["_kind"] == "hr" and p["_site"] is site), None)
            if scoped:
                conn.execute(HRScope.__table__.insert(), [dict(employee_id=scoped["id"], entity_id=ent.id)])
        shift_of = build_person_rows(conn, people, shifts, sites, start)
        on_leave = build_leaves(conn, people, shift_of, policies, holidays_by_loc, start, end)
    with engine.begin() as conn:
        n_logs, n_punches, busiest = build_attendance(conn, people, shift_of, policies, holidays_by_loc, on_leave,
                                                      cams, sites, start, end, args.punch_share, first_log,
                                                      first_punch, india.id)
    db = SessionLocal()
    with engine.begin() as conn:
        build_open_items(conn, db, people, start, end)
    db.close()
    db = SessionLocal()
    with engine.begin() as conn:
        build_misc(conn, db, people, sites, start, end)
    db.close()
    db = SessionLocal()
    with engine.begin() as conn:
        build_structures(conn, db, people, sites)
    db.close()
    with engine.begin() as conn:
        fix_sequences(conn)
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        conn.execute(text("VACUUM ANALYZE"))
        counts = {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in (
            "employees", "attendance_logs", "attendance_punches", "leave_requests", "leave_balances",
            "overtime_approvals", "attendance_corrections", "expense_claims", "expense_lines", "help_tickets",
            "assets", "documents", "review_forms", "notifications", "shift_assignments", "employee_statutory", "employee_salary_structures",
            "departments", "legal_entities")}
    worker = next(p for p in people if p["_kind"] == "worker" and p["is_active"] and p["_site"] is sites[0]
                  and "@acme-load" in p["email"])
    rush = [p["email"] for p in people if p["is_active"] and p["_site"] is sites[0] and p["_kind"] == "worker"][:300]
    out = {"start": start.isoformat(), "end": end.isoformat(), "busiest_day": busiest.isoformat() if busiest else None,
           "password": PASSWORD, "manager30": {"id": m30["id"], "email": m30["email"]},
           "employee": {"id": worker["id"], "email": worker["email"]},
           "sites": {s.name: s.id for s in sites}, "entities": {"india": india.id, "uae": uae.id, "ksa": ksa.id},
           "cameras": {f"{k[0]}:{k[1]}": v.model_camera_id for k, v in cams.items()},
           "rush_emails": rush, "counts": counts, "seconds": round(_time.time() - t_all)}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_out.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k not in ("rush_emails", "cameras")}, indent=1))


if __name__ == "__main__":
    main()
