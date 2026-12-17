"""
First-run setup. Runs on every container start; does nothing once the
database has users (apart from linking any employee to their department).

  DEMO_MODE=true  (default) — sample company: an HR Head, a manager and two
                  employees with attendance, so every screen has data.
  DEMO_MODE=false — a real company: one HR Head, from INITIAL_ADMIN_EMAIL /
                  INITIAL_ADMIN_PASSWORD, plus the employees in INITIAL_EMPLOYEES
                  and initial_employees.json (everyone whose face is linked in
                  the face model; Attendence/export_employees.py
                  writes it). The HR Head adds anyone else via Create user.
                  On a database that already has users, the listed employees
                  it lacks are added only when the list changed since the last
                  start (a new upload), so a restart never brings back someone
                  HR deleted.

Run from the backend/ directory:
    python seed.py
    python seed.py --employees   # add the listed employees missing from an existing
                                 # database (also anyone deleted since: run on purpose)
"""

import hashlib
import json
import sys
import os
from datetime import date, datetime, timedelta
import random
import secrets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.app_setting import AppSetting
from app.models.attendance import AttendanceLog, is_weekend_day
from app.models.department import Department
from app.models.employee import Employee
from app.models.hr_policy import HRPolicy
from app.models.leave import LeaveBalance, LeaveRequest  # noqa — needed for SQLAlchemy mapper resolution
from app.core.config import settings
from app.demo_data import DEMO_ACCOUNTS, REPORTING_LINES


DEFAULT_POLICIES = [
    {
        "policy_name":    "Annual Leave Entitlement",
        "category":       "leave",
        "description":    "Every employee is entitled to 15 earned leaves, 12 casual leaves, and 6 sick leaves per calendar year. Leaves are credited on January 1st each year.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Leave Carry Forward",
        "category":       "leave",
        "description":    "Earned leaves can be carried forward up to a maximum of 30 days. Casual and sick leaves cannot be carried forward and lapse at year end.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Leave Without Pay (LOP)",
        "category":       "leave",
        "description":    "If an employee exhausts their leave balance and takes additional leave, it will be treated as Loss of Pay (LOP). LOP deduction = (Monthly Salary / 26) × LOP Days.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Salary Structure",
        "category":       "salary",
        "description":    "Monthly salary comprises: Basic Pay (prorated by active hours), HRA (40% of basic), Bonus (performance-based). Deductions include: Employee PF (12% of basic), ESI (0.75% if gross ≤ ₹21,000), TDS (as per New Tax Regime 2024-25), and LOP deductions.",
        "effective_date": date(2024, 4, 1),
    },
    {
        "policy_name":    "Working Hours & Overtime",
        "category":       "salary",
        "description":    "Standard working hours are 9 hours per day (9:00 AM to 6:00 PM). Any work beyond 9 hours is treated as overtime. Overtime compensation is at 1.5x the hourly rate and paid in the monthly payroll.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Notice Period",
        "category":       "conduct",
        "description":    "Employees must serve a notice period of 30 days (probation) or 60 days (confirmed). Notice period can be bought out by paying the equivalent salary. Failure to serve notice results in salary deduction.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Probation Period",
        "category":       "conduct",
        "description":    "All new employees undergo a probation period of 6 months from the date of joining. During probation, notice period is 30 days. Benefits such as earned leave and PF are applicable from day one.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Work From Home Policy",
        "category":       "conduct",
        "description":    "Employees may work from home up to 2 days per week with manager approval. WFH days are tracked via the desktop agent. Attendance rules (active hours, late marks) apply equally to WFH days.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Health Insurance Benefits",
        "category":       "benefits",
        "description":    "Company provides group health insurance of ₹5,00,000 per annum covering employee and immediate family (spouse and 2 children). Premium is fully paid by the company. Claims are processed through the HR portal.",
        "effective_date": date(2024, 4, 1),
    },
    {
        "policy_name":    "Internet & Phone Reimbursement",
        "category":       "benefits",
        "description":    "Employees are eligible for internet reimbursement of ₹1,000/month and mobile phone reimbursement of ₹500/month. Claims must be submitted by the 5th of the following month with bills.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Code of Conduct",
        "category":       "conduct",
        "description":    "Employees must maintain professional behavior, respect colleagues, protect company data, and avoid conflicts of interest. Violations may result in a warning letter, suspension, or termination depending on severity.",
        "effective_date": date(2024, 1, 1),
    },
    {
        "policy_name":    "Public Holidays",
        "category":       "general",
        "description":    "The company observes 12 public holidays per year as declared at the beginning of each year. Holiday list is published in January. Working on a public holiday requires prior approval and attracts 2x pay.",
        "effective_date": date(2024, 1, 1),
    },
]


def seed_policies(db):
    if db.query(HRPolicy).count() > 0:
        return
    for p in DEFAULT_POLICIES:
        db.add(HRPolicy(is_active=True, **p))
    db.flush()
    print(f"  Seeded {len(DEFAULT_POLICIES)} default HR policies")


def seed_attendance(db, employee_id: int, days: int = 20):
    today = date.today()
    for i in range(days):
        log_date = today - timedelta(days=i + 1)
        if is_weekend_day(log_date):
            continue
        active = random.randint(240, 480)
        idle = random.randint(30, 120)
        login_dt = datetime.combine(log_date, datetime.min.time()).replace(hour=9, minute=0)
        logout_dt = login_dt + timedelta(minutes=active + idle)
        log = AttendanceLog(
            employee_id=employee_id,
            date=log_date,
            login_time=login_dt,
            logout_time=logout_dt,
            active_minutes=active,
            idle_minutes=idle,
            apps_used=["VSCode", "Chrome", "Slack"] if i % 2 == 0 else ["Figma", "Notion"],
        )
        db.add(log)


def link_departments(db):
    """Give every department name in use a Department row, and link employees to it.

    The departments migration backfills rows from employees.department — but on
    a fresh install it runs BEFORE this script, when there are no employees, so
    the seeded names ("Engineering", "HR", ...) were left as bare strings with
    no Department behind them. Idempotent: only unlinked employees are touched,
    so it is safe to run on every container start and repairs older databases.
    """
    unlinked = (
        db.query(Employee)
        .filter(Employee.department_id.is_(None), Employee.department.isnot(None), Employee.department != "")
        .all()
    )
    for emp in unlinked:
        dept = db.query(Department).filter(Department.name == emp.department).first()
        if dept is None:
            dept = Department(name=emp.department, is_active=True)
            db.add(dept)
            db.flush()
            print(f"  Created department: {dept.name}")
        dept.is_active = True
        emp.department_id = dept.id
    return len(unlinked)


def seed_demo(db):
    """The sample company. Passwords are public (shown on the login page)."""
    created = []
    for account in DEMO_ACCOUNTS:
        data = {k: v for k, v in account.items() if k != "password"}
        employee = Employee(**data, hashed_password=hash_password(account["password"]))
        db.add(employee)
        db.flush()
        created.append(employee)
        print(f"  Created employee: {employee.name} ({employee.email})")

    for emp in created:
        if emp.role == "employee":
            seed_attendance(db, emp.id)

    # Reporting lines, now that every row has an id.
    by_email = {e.email: e for e in created}
    for report_email, manager_email in REPORTING_LINES.items():
        report, manager = by_email.get(report_email), by_email.get(manager_email)
        if report and manager:
            report.reporting_manager_id = manager.id
            print(f"  {report.name} reports to {manager.name}")

    print("  Demo accounts (also listed on the login page):")
    for account in DEMO_ACCOUNTS:
        print(f"    {account['role']:<9}: {account['email']} / {account['password']}")


def seed_initial_admin(db) -> bool:
    """A real deployment's only seeded account: the first HR Head.

    Without one nobody could create users — platform sign-ins always start as
    Employee. Returns False (and creates nothing) if it is not configured.
    """
    email = settings.INITIAL_ADMIN_EMAIL.strip().lower()
    password = settings.INITIAL_ADMIN_PASSWORD
    if not email or len(password) < 8:
        print("DEMO_MODE=false but no initial HR Head configured. Set INITIAL_ADMIN_EMAIL and "
              "INITIAL_ADMIN_PASSWORD (min 8 characters) in backend/.env and restart. "
              "Until then nobody can sign in.")
        return False
    admin = Employee(
        name=settings.INITIAL_ADMIN_NAME, email=email, hashed_password=hash_password(password),
        role="admin", department="HR", designation="HR Head", is_active=True,
    )
    db.add(admin)
    db.flush()
    print(f"  Created HR Head: {admin.email}. Sign in and add your people via Employees > Create user.")
    return True


INITIAL_EMPLOYEES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "initial_employees.json")


def initial_employee_entries(path: str = INITIAL_EMPLOYEES_FILE) -> list[dict]:
    """INITIAL_EMPLOYEES ("email|Name|Department|Designation;...") first, then the
    face model's linked employees from initial_employees.json."""
    entries = []
    for entry in filter(None, (e.strip() for e in settings.INITIAL_EMPLOYEES.split(";"))):
        email, name, department, designation = (entry.split("|") + ["", "", "", ""])[:4]
        entries.append({"email": email, "name": name, "department": department, "designation": designation})
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            entries += json.load(f)
    return entries


def seed_initial_employees(db, path: str = INITIAL_EMPLOYEES_FILE) -> int:
    """Create the listed employees that don't exist yet. Existing ones (same email)
    are never changed, so the first entry for an email wins."""
    created = 0
    for entry in initial_employee_entries(path):
        email = (entry.get("email") or "").strip().lower()
        if not email or db.query(Employee).filter(Employee.email == email).first():
            continue
        db.add(Employee(
            name=(entry.get("name") or "").strip() or email.split("@")[0], email=email,
            hashed_password=hash_password(secrets.token_urlsafe(24)),
            role="employee", department=(entry.get("department") or "").strip() or None,
            designation=(entry.get("designation") or "").strip() or None, is_active=True,
        ))
        db.flush()                     # so a repeated email in the list is seen as existing
        created += 1
        print(f"  Created employee: {email}")
    return created


LIST_KEY = "initial_employees_hash"


def employee_list_changed(db, path: str = INITIAL_EMPLOYEES_FILE) -> bool:
    """Is the employee list different from the one last seeded? Records the new one.
    A new upload with a changed list then fills in its missing employees, while a
    plain restart never brings back someone HR deleted."""
    digest = hashlib.sha256(json.dumps(initial_employee_entries(path), sort_keys=True).encode()).hexdigest()
    row = db.get(AppSetting, LIST_KEY)
    if row is not None and row.value == digest:
        return False
    if row is None:
        db.add(AppSetting(key=LIST_KEY, value=digest))
    else:
        row.value = digest
    return True


def add_missing_employees():
    """`seed.py --employees`: the listed employees an existing database lacks."""
    db = SessionLocal()
    try:
        created = seed_initial_employees(db)
        link_departments(db)
        db.commit()
        print(f"Added {created} employee(s)." if created else "Every listed employee is already there.")
    finally:
        db.close()


def seed_first_root(db) -> bool:
    """Roadmap 20: the first system root from SYSTEM_ROOT_EMAIL (no root yet). True when a root exists."""
    from app.models.system_user import SystemUser
    from app.services import system_root
    system_root.ensure_first_root(db)
    return db.query(SystemUser.id).first() is not None


def print_root_link():
    """`python seed.py --root-link [email]`: a new set-password link for a root that hasn't set a
    password (a server without email). Printed here only: run it on the server."""
    from app.models.system_user import SystemUser
    from app.services import password_links
    args = [a for a in sys.argv[2:] if not a.startswith("-")]
    db = SessionLocal()
    try:
        q = db.query(SystemUser).filter(SystemUser.password_pending_at.isnot(None), SystemUser.is_active == True)  # noqa: E712
        if args:
            q = q.filter(SystemUser.email == args[0].strip().lower())
        user = q.order_by(SystemUser.id).first()
        if user is None:
            print("No system root is waiting to set a password.")
            return
        base = (settings.PUBLIC_APP_URL or "").strip().rstrip("/")
        if not base:
            print("Set PUBLIC_APP_URL (the app's address, e.g. https://hrms.example.com) first.")
            return
        out = password_links.issue(db, user, "new_link", base=base)
        print(f"Set-password link for {user.email} (valid 2 days, works once):")
        print(out["url"])
    finally:
        db.close()


def seed_go_live(db) -> None:
    """45 E: a new real company starts using HR Manager today (no absence before it)."""
    from app.models.org import LegalEntity
    from app.services import location_service
    for e in db.query(LegalEntity).all():
        if not (e.rules or {}).get("go_live"):
            e.rules = {**(e.rules or {}), "go_live": location_service.now_in(e.timezone).date().isoformat()}


def main():
    db = SessionLocal()
    try:
        has_root = seed_first_root(db)
        if db.query(Employee).count() > 0:
            added = 0
            if not settings.DEMO_MODE and employee_list_changed(db):
                added = seed_initial_employees(db)
            linked = link_departments(db)
            db.commit()
            print(f"Database already seeded. Skipping."
                  + (f" Added {added} employee(s) from the new employee list." if added else "")
                  + (f" Linked {linked} employee(s) to departments." if linked else ""))
            return

        if settings.DEMO_MODE:
            seed_demo(db)
        else:
            if not seed_initial_admin(db) and not has_root:
                db.rollback()
                return
            seed_initial_employees(db)
            employee_list_changed(db)          # remember this list: restarts add nothing
            seed_go_live(db)
        link_departments(db)
        seed_policies(db)
        db.commit()
        print("\nSeed complete!")
    except Exception as e:
        db.rollback()
        print(f"Seed failed: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    if "--employees" in sys.argv[1:]:
        add_missing_employees()
    elif "--root-link" in sys.argv[1:]:
        print_root_link()
    else:
        main()
