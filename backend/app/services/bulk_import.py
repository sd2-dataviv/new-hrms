"""
Phase 8 A: bulk registration and opening data from Excel / CSV.

  KINDS                 the four imports and their columns (the template and the checks)
  template(kind)        the .xlsx to fill in
  read_rows(...)        an uploaded .xlsx / .csv -> [(sheet row number, {column key: value})]
  check(db, kind, rows) every row validated, nothing saved: errors by row and column,
                        what would be created / updated
  apply(db, kind, plan) save the good rows; new accounts get a temporary password
                        (must be changed at the first sign-in), returned for the
                        one-time login sheet
  face_zip(...)         photos named by employee code -> the face model (in the background)

People are matched by employee code, else by email: a re-upload updates them.
A blank cell on an update leaves that field as it is.
"""
from __future__ import annotations

import csv
import io
import math
import re
import secrets
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime

from openpyxl import load_workbook
from pydantic import EmailStr, TypeAdapter, ValidationError
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.langs import LANGS
from app.core.security import pwd_context
from app.models.agency import Agency
from app.models.compliance import ALLOWANCE_LABELS, EmployeeAllowance, EmployeeLoan, EmployeeStatutory
from app.models.employee import NO_EMAIL_DOMAIN, Employee
from app.models.leave import LEAVE_DEFAULTS, LeaveBalance
from app.services import leave_types
from app.models.location import Location
from app.models.org import Division
from app.models.shift import Shift, ShiftAssignment
from app.models.shopfloor import ProductionLine
from app.schemas.employee import check_join_date, check_person_name, check_plain
from app.services import department_service, excel

MAX_ROWS = 5000
MAX_FILE_BYTES = 10 * 1024 * 1024
TEMP_PASSWORD_ROUNDS = 10          # random 12-character passwords, changed at the first sign-in
_EMAIL = TypeAdapter(EmailStr)
_YES, _NO = {"yes", "y", "true", "1", "haan", "ha"}, {"no", "n", "false", "0", "nahi", ""}
_STAT_PREFIX = {"UAN": "uan", "ESIC IP number": "esic_ip", "PAN": "pan", "IFSC": "bank_ifsc",
                "Bank account": "bank_account", "IBAN": "iban", "Bank routing / bank code": "bank_routing_code",
                "Labour card / Iqama number": "wps_person_id", "TRN": "trn", "NIS number": "nis_number"}
STATUTORY_KEYS = ("uan", "pf_number", "esic_ip", "pan", "bank_name", "bank_account", "bank_ifsc", "payment_mode",
                  "wps_person_id", "iban", "bank_routing_code", "trn", "nis_number")       # §79: Jamaica


# 28 P, part 5: the column names other HRMS exports use (Keka, greytHR, Zoho People, RazorpayX Payroll and the
# like), so their export files map to our columns without editing; compared after _norm (case, spaces, dots)
ALIASES = {
    "employee_code": ["employee number", "employee no", "employee id", "emp code", "emp id", "emp no", "staff id",
                      "employee code number", "empcode", "id"],
    "name": ["full name", "employee name", "display name", "name of employee", "emp name"],
    "email": ["work email", "official email", "email id", "email address", "work email address", "office email"],
    "phone": ["mobile", "mobile number", "mobile phone", "work phone", "phone number", "contact number"],
    "designation": ["job title", "designation name", "title", "position"],
    "department": ["department name", "dept"],
    "site": ["location", "work location", "branch", "office location", "office", "location name"],
    "division": ["business unit", "sub department"],
    "manager_code": ["reporting manager employee number", "reporting manager id", "manager employee id",
                     "reporting manager code", "manager id", "reports to employee number", "reporting to emp code"],
    "employment_type": ["worker type", "employee type", "employment status type"],
    "monthly_salary": ["monthly gross", "gross salary", "monthly ctc gross", "gross monthly"],
    "ctc": ["annual ctc", "ctc annual", "cost to company", "yearly ctc"],
    "join_date": ["date of joining", "doj", "joining date", "hire date", "date joined"],
    "nationality": ["country of citizenship"],
    "uan": ["uan number", "uan no", "universal account number"],
    "pf_number": ["pf number", "pf no", "pf account number", "epf number"],
    "esic_ip": ["esi number", "esic number", "esi no", "esic no", "ip number"],
    "pan": ["pan number", "pan no", "pan card number"],
    "bank_name": ["bank name", "name of bank"],
    "bank_account": ["bank account number", "account number", "account no", "bank a c no", "bank ac number"],
    "bank_ifsc": ["ifsc code", "ifsc", "bank ifsc", "ifsc no"],
    "payment_mode": ["payment type", "salary payment mode"],
}


def C(key, label, required=False, help=""):
    return {"key": key, "label": label, "required": required, "help": help}


# §83: a Jamaican month's columns (key, label), each a side of a payslip line (jamaica_payroll.CODES)
JM_YTD_LINES = (("nis_employee", "NIS employee"), ("nis_employer", "NIS employer"),
                ("nht_employee", "NHT employee"), ("nht_employer", "NHT employer"),
                ("edtax_employee", "Education Tax employee"), ("edtax_employer", "Education Tax employer"),
                ("paye", "PAYE"), ("heart", "HEART (employer)"),
                ("pension_employee", "Pension employee"), ("pension_employer", "Pension employer"))


KINDS = {
    "employees": {
        "label": "Employees",
        "description": "New employees and changes to existing ones, matched by employee code (or email). "
                       "New ones get a temporary password on a one-time login sheet.",
        "columns": [
            C("employee_code", "Employee code", True, "Your number for the person, e.g. E1023. They can sign in with it."),
            C("name", "Name", True, "Full name"),
            C("email", "Email", help="Optional: without one they sign in with the employee code"),
            C("phone", "Phone", help="e.g. +919812345678"),
            C("role", "Role", help="employee (default) or manager"),
            C("designation", "Designation"),
            C("department", "Department", help="One from Organisation → Departments"),
            C("site", "Site", help="The site's name, as on Organisation (blank: the default site)"),
            C("division", "Division", help="A division of the site's company"),
            C("manager_code", "Manager's employee code", help="Their reporting manager (may be in this file)"),
            C("shift", "Shift", help="The shift's name, from the joining date"),
            C("line", "Production line", help="The line's name (Shop floor)"),
            C("employment_type", "Employment type", help="full_time, part_time, contract or intern"),
            C("pay_basis", "Pay basis", help="monthly (default), daily, hourly, piece, stipend (interns) or unpaid"),
            C("monthly_salary", "Monthly salary", help="For monthly pay"),
            C("pay_rate", "Daily / hourly rate", help="For daily or hourly pay"),
            C("salary_structure", "Salary structure", help="New people on monthly pay (India): the structure's name"),
            C("ctc", "CTC a year", help="With a salary structure: the monthly salary is worked out from it"),
            C("agency", "Agency", help="The contractor agency's name, for agency staff"),
            C("join_date", "Joining date", help="YYYY-MM-DD or DD-MM-YYYY"),
            C("nationality", "Nationality", help="2-letter country code: IN, AE, SA, QA, KW, OM, BH, PK, ..."),
            C("skill_grade", "Skill grade", help="unskilled, semi_skilled, skilled or highly_skilled"),
            C("device_user_id", "Device user ID", help="Their number on the biometric machine"),
            C("outdoor", "Works outdoors", help="yes / no (the Gulf midday ban)"),
            C("ramadan_hours", "Ramadan hours", help="yes / no"),
            C("multi_site", "Works at several sites", help="yes / no"),
            C("language", "Language", help="en, hi or ar"),
            C("uan", "UAN (PF)", help="12 digits"), C("pf_number", "PF member no."),
            C("esic_ip", "ESIC IP number", help="10 digits"), C("pan", "PAN"),
            C("bank_name", "Bank"), C("bank_account", "Bank account"), C("bank_ifsc", "IFSC"),
            C("payment_mode", "Payment mode", help="bank or cash"),
            C("wps_person_id", "Labour card / Iqama / QID / Civil ID / CPR"),
            C("iban", "IBAN"), C("bank_routing_code", "Bank routing / bank code"),
            C("trn", "TRN (Jamaica)", help="9 digits"), C("nis_number", "NIS number (Jamaica)"),
        ],
    },
    "leave_balances": {
        "label": "Leave balances",
        "description": "Opening leave balances: the year's total and what is already used. A re-upload replaces them.",
        "columns": [
            C("employee_code", "Employee code", True),
            C("leave_type", "Leave type", True, ", ".join(LEAVE_DEFAULTS) + " or a yearly type of your own (its code)"),
            C("year", "Year", True, "e.g. 2026"),
            C("total_days", "Total days", True, "The year's entitlement, including days carried over"),
            C("used_days", "Days used", help="Already taken this year (default 0)"),
            C("carried_days", "Carried over", help="Of the total, days brought from last year (default 0)"),
        ],
    },
    "loans": {
        "label": "Loans and advances",
        "description": "Loans and salary advances still to be recovered: the balance left and the monthly instalment.",
        "columns": [
            C("employee_code", "Employee code", True),
            C("kind", "Kind", help="loan or advance (default advance)"),
            C("balance", "Balance to recover", True),
            C("instalment", "Monthly instalment", True),
            C("start", "First recovery month", True, "YYYY-MM, e.g. 2026-12"),
            C("reason", "Reason"),
        ],
    },
    "ytd": {                                                    # 28 P, part 5: a mid-year switch
        "label": "The year so far (from the old payroll)",
        "description": "Each month already paid by the old payroll this financial year: gross, basic, HRA, PF, ESI, "
                       "PT and TDS. Counted in the TDS projection, the 80C / PT deductions and Form 130; not in the "
                       "statutory dues (the old system paid and filed those months).",
        "columns": [
            C("employee_code", "Employee code", True),
            C("month", "Month", True, "YYYY-MM, e.g. 2026-04"),
            C("gross", "Gross", True),
            C("basic", "Basic + DA"),
            C("hra", "HRA"),
            C("pf", "PF (employee)"),
            C("esi", "ESI (employee)"),
            C("pt", "Professional tax"),
            C("tds", "TDS", True),
        ],
    },
    "ytd_jm": {                                                 # §83: a Jamaican company's mid-year start
        "label": "The year so far, Jamaica (from the old payroll)",
        "description": "Each month the old payroll paid this calendar year: gross and both sides of NIS, NHT, Education "
                       "Tax and the pension, PAYE and HEART. Counted in the P45, the P24s, the S02 and the pension "
                       "notice; never in the S01 or the dues (the old system filed and paid those months).",
        "columns": [
            C("employee_code", "Employee code", True),
            C("month", "Month", True, "YYYY-MM, e.g. 2026-01"),
            C("gross", "Gross", True),
            C("statutory_income", "Statutory income", help="Blank: gross less NIS and pension (employee)"),
            *[C(k, label) for k, label in JM_YTD_LINES],
        ],
    },
    "allowances": {
        "label": "Allowances (Gulf)",
        "description": "Contract allowances: housing, transport, food, other (monthly) and the air ticket (a year).",
        "columns": [
            C("employee_code", "Employee code", True),
            C("kind", "Allowance", True, "housing, transport, food, other or air_ticket"),
            C("amount", "Amount", True, "Monthly; the air ticket: its value a year"),
            C("effective_from", "From", True, "YYYY-MM-DD"),
        ],
    },
    # Phase 14 C: the assets register (laptops, phones, tools, ...), optionally already with someone
    "assets": {
        "label": "Assets",
        "description": "Laptops, phones, tools, vehicles, uniforms: one row each. A tag is made when empty; "
                       "'Held by' records it as already handed over.",
        "columns": [],          # filled below from services/assets.IMPORT_COLUMNS
    },
}


def _asset_columns():
    from app.services.assets import IMPORT_COLUMNS
    return [C(k, label, req, help_) for k, label, req, help_ in IMPORT_COLUMNS]


KINDS["assets"]["columns"] = _asset_columns()


class ImportError_(ValueError):
    """The file itself can't be read (not a row error)."""


# ─────────────────────────────────────────────────────────────── the file

def _norm(h) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h or "").lower().replace("*", ""))


def custom_columns(db: Session, kind: str) -> list[dict]:
    """Phase 10 B: the active custom fields as extra employee columns ("custom.<key>")."""
    if kind != "employees":
        return []
    from app.services import custom_fields
    return [C(f"custom.{f.key}", f.label, False, (f.help or "") + (f" One of: {', '.join(f.options or [])}"
                                                                    if f.type == "select" else f" ({f.type})"))
            for f in custom_fields.definitions(db)]


def template(kind: str, extra: list[dict] | None = None) -> bytes:
    cols = KINDS[kind]["columns"] + (extra or [])
    book = excel.Book()
    book.sheet(KINDS[kind]["label"], [c["label"] + (" *" if c["required"] else "") for c in cols],
               [_example(kind)], note="Fill one row per person from row 4. * = required. Delete the example row.")
    book.sheet("Help", ["Column", "Required", "What to fill"],
               [[c["label"], "yes" if c["required"] else "", c["help"]] for c in cols])
    return book.bytes()


def _example(kind: str) -> list:
    ex = {
        "employees": {"employee_code": "E1023", "name": "Ravi Kumar", "phone": "+919812345678", "role": "employee",
                      "designation": "Machine operator", "department": "Production", "pay_basis": "monthly",
                      "monthly_salary": 18000, "join_date": "2025-04-01", "nationality": "IN",
                      "skill_grade": "semi_skilled", "outdoor": "no", "language": "hi", "payment_mode": "bank"},
        "leave_balances": {"employee_code": "E1023", "leave_type": "earned", "year": date.today().year,
                           "total_days": 15, "used_days": 3},
        "ytd": {"employee_code": "E1023", "month": "2026-04", "gross": 30000, "basic": 15000, "hra": 6000, "pf": 1800,
                "esi": 0, "pt": 200, "tds": 0},
        "ytd_jm": {"employee_code": "E1023", "month": f"{date.today().year}-01", "gross": 300000, "statutory_income": "",
                   "nis_employee": 9000, "nis_employer": 9000, "nht_employee": 6000, "nht_employer": 9000,
                   "edtax_employee": 6547.5, "edtax_employer": 10185, "paye": 30957, "heart": 9000,
                   "pension_employee": 0, "pension_employer": 0},
        "loans": {"employee_code": "E1023", "kind": "advance", "balance": 5000, "instalment": 1000,
                  "start": f"{date.today():%Y-%m}", "reason": "Festival advance"},
        "allowances": {"employee_code": "E1023", "kind": "housing", "amount": 1500,
                       "effective_from": f"{date.today():%Y-%m}-01"},
        "assets": {"category": "Laptop", "name": "Dell Latitude 5440", "serial": "5CG1234XYZ",
                   "purchase_date": "2025-06-15", "cost": 72000, "warranty_end": "2028-06-14", "condition": "good",
                   "holder_code": "E1023"},
    }[kind]
    return [ex.get(c["key"], "") for c in KINDS[kind]["columns"]]


def sheet_rows(file_name: str, data: bytes, delimiter: str = ",") -> list[tuple[int, list]]:
    """[(row number, [cells])] of an uploaded .csv or .xlsx (its first sheet), as written (§78 B: statements too)."""
    name = (file_name or "").lower()
    if name.endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        return [(i + 1, r) for i, r in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter))]
    if name.endswith((".xlsx", ".xlsm")):
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise ImportError_("This is not an Excel file we can read: save it as .xlsx (or .csv)")
        ws = wb.worksheets[0]
        return [(i + 1, list(r)) for i, r in enumerate(ws.iter_rows(values_only=True))]
    raise ImportError_("Upload the template as .xlsx or .csv")


def read_rows(kind: str, file_name: str, data: bytes, extra: list[dict] | None = None,
              columns: list[dict] | None = None) -> list[tuple[int, dict]]:
    """[(row number in the sheet, {key: value})]; blank rows and the example row skipped.
    columns: a sheet that is not one of KINDS (26 G: the monthly inputs)."""
    if len(data) > MAX_FILE_BYTES:
        raise ImportError_("The file is larger than 10 MB")
    cols = (columns if columns is not None else KINDS[kind]["columns"]) + (extra or [])
    by_name = {}
    for c in cols:                                             # 28 P: other HRMS's names first, ours win
        for a in ALIASES.get(c["key"], []) if kind in ("employees", "ytd", "ytd_jm") else []:
            by_name.setdefault(_norm(a), c["key"])
    for c in cols:
        by_name[_norm(c["key"])] = c["key"]
        by_name[_norm(c["label"])] = c["key"]
    raw = sheet_rows(file_name, data)
    header_at, mapping = None, {}
    # the header row is found by its key column: the employee code (the assets file: the category)
    anchor = next((c for c in cols if c["key"] == "employee_code"), None) or next(c for c in cols if c["required"])
    for n, r in raw[:10]:
        m = {i: by_name[_norm(v)] for i, v in enumerate(r) if _norm(v) in by_name}
        if anchor["key"] in m.values():
            header_at, mapping = n, m
            break
    if header_at is None:
        raise ImportError_(f"No header row with a '{anchor['label']}' column: use the template")
    # Employees: a file of changes only needs the code (a new person's name is checked per row)
    needed = [c for c in cols if c["required"] and (kind != "employees" or c["key"] == "employee_code")]
    missing = [c["label"] for c in needed if c["key"] not in mapping.values()]
    if missing:
        raise ImportError_("Missing column(s): " + ", ".join(missing))
    out, example = [], (_example(kind) if columns is None else []) + [""] * len(extra or [])
    for n, r in raw:
        if n <= header_at:
            continue
        row = {key: r[i] if i < len(r) else None for i, key in mapping.items()}
        if all(v is None or str(v).strip() == "" for v in row.values()):
            continue
        if [str(row.get(c["key"]) if row.get(c["key"]) is not None else "") for c in cols] == [str(x) for x in example]:
            continue                                   # the template's example row left in
        out.append((n, row))
    if len(out) > MAX_ROWS:
        raise ImportError_(f"{len(out)} rows: at most {MAX_ROWS} in one file (split it)")
    return out


# ─────────────────────────────────────────────────────────────── values

def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _num(v, what: str) -> float | None:
    s = _s(v).replace(",", "")
    if s == "":
        return None
    try:
        x = float(s)
    except ValueError:
        raise ValueError(f"{what}: a number")
    if not math.isfinite(x):                                # NaN / inf would be saved and break the screens
        raise ValueError(f"{what}: a number")
    if x < 0:
        raise ValueError(f"{what}: 0 or more")
    if x > NUM_MAX:
        raise ValueError(f"{what}: at most {NUM_MAX:,}")
    return x


NUM_MAX = 1_000_000_000          # any amount or count in a sheet


def _capped(x: float | None, what: str) -> float | None:
    """The employee form's cap (1 crore a month), for salary and rate columns."""
    from app.schemas.employee import MAX_MONTHLY_SALARY
    if x is not None and x > MAX_MONTHLY_SALARY:
        raise ValueError(f"{what}: at most {MAX_MONTHLY_SALARY:,}")
    return x


def _date(v, what: str) -> date | None:
    if v is None or _s(v) == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _s(v)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"{what}: a date like 2025-04-01 or 01-04-2025")


def _bool(v, what: str) -> bool | None:
    s = _s(v).lower()
    if s == "":
        return None
    if s in _YES:
        return True
    if s in _NO:
        return False
    raise ValueError(f"{what}: yes or no")


def _choice(v, allowed, what: str) -> str | None:
    s = _s(v).lower().replace("-", "_").replace(" ", "_")
    if s == "":
        return None
    if s not in allowed:
        raise ValueError(f"{what}: one of {', '.join(allowed)}")
    return s


# ─────────────────────────────────────────────────────────────── checking

@dataclass
class Plan:
    kind: str
    rows: int = 0
    errors: list = field(default_factory=list)          # [{"row", "column", "message"}]
    items: list = field(default_factory=list)           # [(row, action, data)] for the good rows
    error_rows: set = field(default_factory=set)
    warnings: list = field(default_factory=list)        # roadmap 22: imported anyway, but worth a look

    def err(self, row: int, column: str, message: str):
        self.errors.append({"row": row, "column": column, "message": message})
        self.error_rows.add(row)

    def warn(self, row: int, column: str, message: str):
        self.warnings.append({"row": row, "column": column, "message": message})

    labels: dict = field(default_factory=dict)        # Phase 10 B: custom columns' labels

    def view(self, file_name: str = "") -> dict:
        label = {**{c["key"]: c["label"] for c in KINDS[self.kind]["columns"]}, **self.labels}
        return {"kind": self.kind, "file_name": file_name, "rows": self.rows,
                "ok_rows": len(self.items), "error_rows": len(self.error_rows),
                "creates": sum(1 for _, a, _ in self.items if a == "create"),
                "updates": sum(1 for _, a, _ in self.items if a == "update"),
                "errors": [{**e, "column": label.get(e["column"], e["column"])} for e in self.errors[:1000]],
                "warnings": [{**w, "column": label.get(w["column"], w["column"])} for w in self.warnings[:1000]],
                "preview": [{"row": r, "action": a, "summary": d.get("_summary", "")} for r, a, d in self.items[:50]]}


class _Lookup:
    """Names in the file -> rows in the database, read once."""

    def who(self, e: Employee) -> str:
        """Their name, or "another person" when they are outside the importer's companies."""
        if self.scope is not None and e.id not in self.scope.employee_ids:
            return "another person"
        return e.name

    def __init__(self, db: Session):
        self.db = db
        q = db.query(Employee).execution_options(skip_scope=True)
        self.by_code = {e.employee_code: e for e in q.filter(Employee.employee_code.isnot(None))}
        self.by_email = {e.email.lower(): e for e in q}
        self.device = {e.device_user_id: e.id for e in q.filter(Employee.device_user_id.isnot(None))}
        self.sites = {l.name.strip().lower(): l for l in db.query(Location).filter(Location.is_active == True)}  # noqa: E712
        self.default_site = next((l for l in self.sites.values() if l.is_default), None)
        from app.services import org_scope
        self.scoped_sites = org_scope.scoped_site_ids(db)        # an HR Head of some companies
        self.scope = org_scope.current(db)
        self.divisions = {(d.entity_id, d.name.strip().lower()): d for d in db.query(Division).filter(Division.is_active == True)}  # noqa: E712
        self.shifts = {s.name.strip().lower(): s for s in db.query(Shift).filter(Shift.is_active == True)}  # noqa: E712
        self.lines = {l.name.strip().lower(): l for l in db.query(ProductionLine).filter(ProductionLine.is_active == True)}  # noqa: E712
        self.agencies = {a.name.strip().lower(): a for a in db.query(Agency).filter(Agency.is_active == True)}  # noqa: E712
        from app.models.department import Department
        self.departments = {x.name.strip().lower() for x in db.query(Department)   # 37 B3: no new ones by import
                            .filter(Department.is_active == True)}  # noqa: E712  (switched off: refused)
        from app.services import custom_fields
        self.custom_defs = custom_fields.definitions(db)


def check(db: Session, kind: str, rows: list[tuple[int, dict]], skip_required_custom: bool = False) -> Plan:
    """skip_required_custom: the Day-1 hire (Phase 11 D) fills required custom fields later,
    as a task, instead of refusing the hire."""
    plan = Plan(kind=kind, rows=len(rows))
    look = _Lookup(db)
    if kind == "employees":
        _check_employees(plan, look, rows, skip_required_custom)
        _check_limits(db, plan)
    elif kind == "assets":                       # Phase 14 C
        from app.services import assets
        assets.import_check(db, plan, rows)
    else:
        _check_opening(db, plan, look, kind, rows)
    return plan


def _check_employees(plan: Plan, look: _Lookup, rows, skip_required_custom: bool = False):
    from app.routers.compliance import StatutoryIn
    from app.schemas.employee import _clean_code, _validate_phone
    from app.services import custom_fields
    custom_defs = {f.key: f for f in look.custom_defs}
    plan.labels.update({f"custom.{f.key}": f.label for f in look.custom_defs})
    seen_code, seen_email, seen_device = {}, {}, {}
    file_codes = set()
    for n, r in rows:
        try:
            c = _clean_code(_s(r.get("employee_code")))
            if c:
                file_codes.add(c)
        except ValueError:
            pass
    for n, r in rows:
        d, bad = {}, plan.err
        before = len(plan.errors)

        def field_(key, fn):
            try:
                return fn()
            except ValueError as e:
                bad(n, key, str(e).replace("Value error, ", ""))
                return None

        code = field_("employee_code", lambda: _clean_code(_s(r.get("employee_code"))))
        if not code and not any(e["row"] == n and e["column"] == "employee_code" for e in plan.errors):
            bad(n, "employee_code", "Required")
        if code in seen_code:
            bad(n, "employee_code", f"Also on row {seen_code[code]}")
        elif code:
            seen_code[code] = n
        email = _s(r.get("email")).lower()
        if email:
            try:
                email = str(_EMAIL.validate_python(email)).lower()
            except ValidationError:
                bad(n, "email", "Not a valid email address")
                email = ""
        existing = look.by_code.get(code) if code else None
        if existing is None and email:
            existing = look.by_email.get(email)
            if existing is not None and existing.employee_code and existing.employee_code != code:
                bad(n, "email", f"Belongs to {look.who(existing)}"
                                + (f" (code {existing.employee_code})" if look.who(existing) == existing.name else ""))
                existing = None
            elif existing is not None and code:
                # 39 BUG-03: a person without a code is matched by email only when the name agrees too
                row_name = " ".join(_s(r.get("name")).split()).lower()
                if row_name and row_name != " ".join((existing.name or "").split()).lower():
                    bad(n, "email", f"Belongs to {look.who(existing)}, who has no employee code: the name differs")
                    existing = None
                else:
                    plan.warn(n, "employee_code", f"{existing.name} is matched by email and gets the code {code}")
        if email:
            other = look.by_email.get(email)
            if other is not None and (existing is None or other.id != existing.id):
                bad(n, "email", f"Already used by {look.who(other)}")
            if email in seen_email:
                bad(n, "email", f"Also on row {seen_email[email]}")
            seen_email[email] = n
        if email.endswith("@" + NO_EMAIL_DOMAIN):
            bad(n, "email", "Leave it blank instead")
        if (email and existing is not None and (existing.email or "").lower() != email
                and not (existing.email or "").lower().endswith("@" + NO_EMAIL_DOMAIN)):
            bad(n, "email", "Change the email on the person's page (Change Email ends their sessions and tells "
                            "the old address)")
        name = _s(r.get("name"))
        if not name and existing is None:
            bad(n, "name", "Required for a new employee")
        elif name:
            name = field_("name", lambda: check_person_name(name)) or ""
        d.update(code=code, email=email or None, name=name or None, existing=existing)
        d["phone"] = field_("phone", lambda: _validate_phone(_s(r.get("phone")) or None))
        d["role"] = field_("role", lambda: _choice(r.get("role"), ("employee", "manager"), "Role"))
        d["designation"] = field_("designation", lambda: check_plain(_s(r.get("designation")))) or None
        d["department"] = _s(r.get("department")) or None
        if d["department"] and d["department"].lower() not in look.departments:
            bad(n, "department", f"No department '{d['department']}': add it under Organisation → Departments first")
        site_name = _s(r.get("site")).lower()
        site = look.sites.get(site_name) if site_name else None
        if site_name and site is None:
            bad(n, "site", f"No active site called '{_s(r.get('site'))}' (Organisation → sites)")
        if not site_name and existing is None and look.scoped_sites is not None:   # roadmap 22
            if not look.scoped_sites:
                bad(n, "site", "Your company has no site yet: ask for a factory to be added first")
            elif len(look.scoped_sites) > 1:
                bad(n, "site", "Write the site: you manage more than one")
        d["site"] = site
        div_name = _s(r.get("division")).lower()
        if div_name:
            ent_site = site or (existing.location if existing is not None and existing.location_id else None) or look.default_site
            div = look.divisions.get((ent_site.entity_id if ent_site else None, div_name))
            if div is None:
                bad(n, "division", f"No division '{_s(r.get('division'))}' in that site's company")
            d["division"] = div
        mgr = _s(r.get("manager_code")).upper()
        if mgr:
            if mgr == code:
                bad(n, "manager_code", "Can't be their own manager")
            elif mgr not in look.by_code and mgr not in file_codes:
                bad(n, "manager_code", f"No employee with code {mgr} (here or in the file)")
            elif mgr in look.by_code and not look.by_code[mgr].is_active and mgr not in file_codes:
                bad(n, "manager_code", f"{mgr} is not active: choose an active manager")
            d["manager_code"] = mgr
        shift_name = _s(r.get("shift")).lower()
        if shift_name:
            d["shift"] = look.shifts.get(shift_name)
            if d["shift"] is None:
                bad(n, "shift", f"No active shift called '{_s(r.get('shift'))}'")
        line_name = _s(r.get("line")).lower()
        if line_name:
            d["line"] = look.lines.get(line_name)
            if d["line"] is None:
                bad(n, "line", f"No production line called '{_s(r.get('line'))}'")
        agency_name = _s(r.get("agency")).lower()
        if agency_name:
            d["agency"] = look.agencies.get(agency_name)
            if d["agency"] is None:
                bad(n, "agency", f"No active agency called '{_s(r.get('agency'))}'")
        d["employment_type"] = field_("employment_type", lambda: _choice(
            r.get("employment_type"), ("full_time", "part_time", "contract", "intern"), "Employment type"))
        d["pay_basis"] = field_("pay_basis", lambda: _choice(r.get("pay_basis"), ("monthly", "daily", "hourly", "piece",
                                                                               "stipend", "unpaid"),
                                                             "Pay basis"))
        d["monthly_salary"] = field_("monthly_salary", lambda: _capped(_num(r.get("monthly_salary"), "Monthly salary"),
                                                                      "Monthly salary"))
        d["pay_rate"] = field_("pay_rate", lambda: _capped(_num(r.get("pay_rate"), "Rate"), "Rate"))
        basis = d["pay_basis"] or (existing.pay_basis if existing is not None else "monthly")
        if basis in ("daily", "hourly") and not (d["pay_rate"] or (existing is not None and existing.pay_rate)):
            bad(n, "pay_rate", f"Give the {basis} rate for {basis} pay")
        d["join_date"] = field_("join_date", lambda: check_join_date(_date(r.get("join_date"), "Joining date")))
        _structure_cells(look.db, plan, n, r, d, existing, basis, bad, field_)  # 26 D
        if existing is None and not _s(r.get("join_date")):          # roadmap 22: a new person, no joining day
            plan.warn(n, "join_date", "No joining day: the days before today count as absent (unpaid). "
                                      "Fill it in for people already working here.")
        nat = _s(r.get("nationality")).upper()
        if nat and not re.fullmatch(r"[A-Z]{2}", nat):
            bad(n, "nationality", "A 2-letter country code, e.g. IN or AE")
        d["nationality"] = nat or None
        d["skill_grade"] = field_("skill_grade", lambda: _choice(
            r.get("skill_grade"), ("unskilled", "semi_skilled", "skilled", "highly_skilled"), "Skill grade"))
        dev = _s(r.get("device_user_id"))
        if dev:
            owner = look.device.get(dev)
            if owner is not None and (existing is None or owner != existing.id):
                bad(n, "device_user_id", f"Device user ID {dev} already belongs to someone else")
            if dev in seen_device:
                bad(n, "device_user_id", f"Also on row {seen_device[dev]}")
            seen_device[dev] = n
            if len(dev) > 20:
                bad(n, "device_user_id", "At most 20 characters")
        d["device_user_id"] = dev or None
        for k, label in (("outdoor", "Works outdoors"), ("ramadan_hours", "Ramadan hours"), ("multi_site", "Several sites")):
            d[k] = field_(k, lambda k=k, label=label: _bool(r.get(k), label))
        d["language"] = field_("language", lambda: _choice(r.get("language"), LANGS, "Language"))
        stat = {k: _s(r.get(k)) or None for k in STATUTORY_KEYS}
        if any(stat.values()):
            if stat["payment_mode"]:
                stat["payment_mode"] = stat["payment_mode"].lower()
            try:
                d["statutory"] = StatutoryIn(**stat).model_dump(exclude_none=True)
            except ValidationError as e:
                for x in e.errors():
                    msg = x["msg"].replace("Value error, ", "")
                    col = x["loc"][0] if x.get("loc") else _STAT_PREFIX.get(msg.split(":")[0].strip(), "statutory")
                    bad(n, str(col) if col in STATUTORY_KEYS else "statutory", msg)
        # Phase 10 B: custom fields ("custom.<key>" columns), checked against their definitions
        custom = {}
        for key, f in custom_defs.items():
            raw = r.get(f"custom.{key}")
            if raw is None or _s(raw) == "":
                continue
            try:
                custom[key] = custom_fields.coerce(f, raw if isinstance(raw, (date, datetime)) else _s(raw))
            except ValueError as e:
                bad(n, f"custom.{key}", str(e))
        if existing is None and not skip_required_custom:
            missing_req = [f.label for f in custom_defs.values() if f.required and f.key not in custom]
            if missing_req:
                bad(n, f"custom.{next(f.key for f in custom_defs.values() if f.label == missing_req[0])}",
                    f"{', '.join(missing_req)}: required")
        d["custom"] = custom
        if len(plan.errors) == before:
            d["_summary"] = (f"{'Update' if existing is not None else 'New'}: {d['name'] or existing.name} ({code})"
                             + (f", {site.name}" if site else "") + ("" if email else ", no email"))
            plan.items.append((n, "update" if existing is not None else "create", d))
    _check_manager_loops(plan, look)


def _check_limits(db: Session, plan: Plan) -> None:
    """56 C2: new people past their company's employee limit (the save refuses them anyway)."""
    from app.services import company_limits, org_scope
    scoped = org_scope.first_site_id(db)
    adds: dict = {}
    for n, action, d in plan.items:
        if action == "create":
            site = d.get("site")
            sid = site.id if site is not None else scoped if scoped and scoped > 0 else None
            adds.setdefault(company_limits.home_id(db, sid), []).append(n)
    for eid, rows in adds.items():
        got = company_limits.room(db, eid)
        if got is not None and len(rows) > got[1]:
            e, left = got
            text = company_limits.refusal_text(db, e, "employees", company_limits.limits_of(e)["employees"])
            for n in rows[left:]:
                plan.err(n, "site", text)
    plan.items = [it for it in plan.items if it[0] not in plan.error_rows]


def _check_manager_loops(plan: Plan, look: _Lookup) -> None:
    """37 A3: the reporting lines after the import must not go round in a circle."""
    by_id = {e.id: e.employee_code for e in look.by_code.values()}
    boss = {e.employee_code: by_id.get(e.reporting_manager_id) for e in look.by_code.values()}
    rows = {}
    for n, _a, d in plan.items:
        if d.get("manager_code"):
            boss[d["code"]] = d["manager_code"]
            rows[d["code"]] = n
    for code, n in rows.items():
        seen, cur = {code}, boss.get(code)
        while cur and cur not in seen:
            seen.add(cur)
            cur = boss.get(cur)
        if cur == code:
            plan.err(n, "manager_code", "This makes a reporting loop (someone ends up managing their own manager)")
    while True:                                  # a manager new in this file whose row is skipped
        kept = {d["code"] for r, _a, d in plan.items if r not in plan.error_rows}
        drop = [(r, d) for r, _a, d in plan.items if r not in plan.error_rows and d.get("manager_code")
                and d["manager_code"] not in look.by_code and d["manager_code"] not in kept]
        if not drop:
            break
        for r, d in drop:
            plan.err(r, "manager_code", f"Their manager {d['manager_code']} is on a row with errors")
    plan.items[:] = [it for it in plan.items if it[0] not in plan.error_rows]


def _at_jamaica(db: Session, emp: Employee) -> bool:
    from app.services import jamaica_payroll, org_scope
    return jamaica_payroll.is_jamaica(org_scope.entity_of(db, emp))


def _jm_month(r: dict) -> dict:
    """§83: a Jamaican month's figures and its payslip lines, in jamaica_payroll.statutory's shape."""
    from app.services import jamaica_payroll
    gross = _num(r.get("gross"), "Gross")
    if not gross:
        raise ValueError("Gross: more than 0")
    v = {k: round(_num(r.get(k), label) or 0.0, 2) for k, label in JM_YTD_LINES}
    given = _num(r.get("statutory_income"), "Statutory income")
    income = round(given if given is not None else max(0.0, gross - v["nis_employee"] - v["pension_employee"]), 2)
    sides = {"pension": (v["pension_employee"], v["pension_employer"]), "nis": (v["nis_employee"], v["nis_employer"]),
             "nht": (v["nht_employee"], v["nht_employer"]), "edtax": (v["edtax_employee"], v["edtax_employer"]),
             "paye": (v["paye"], 0.0), "heart": (0.0, v["heart"])}
    lines = [{"code": c, "label": jamaica_payroll.LABELS[c], "employee": e, "employer": er,
              "wage": income if c in ("edtax", "paye") else round(gross, 2)}
             for c, (e, er) in sides.items() if e or er or c == "paye"]        # PAYE's line carries the income
    return {"gross": round(gross, 2), "statutory_income": income, **v, "social_items": lines}


def _check_opening(db: Session, plan: Plan, look: _Lookup, kind: str, rows):
    seen = {}
    for n, r in rows:
        before = len(plan.errors)
        code = _s(r.get("employee_code")).upper()
        emp = look.by_code.get(code)
        if not code:
            plan.err(n, "employee_code", "Required")
        elif emp is None:
            plan.err(n, "employee_code", f"No employee with code {code}: import the employees first")
        d = {"employee": emp}
        try:
            if kind == "leave_balances":
                d["leave_type"] = _choice(r.get("leave_type"), tuple(leave_types.yearly_codes(db)), "Leave type")
                if d["leave_type"] is None:
                    raise ValueError("Leave type: required")
                year = _num(r.get("year"), "Year")
                if year is None or not 2000 <= year <= 2100:
                    raise ValueError("Year: e.g. 2026")
                d["year"] = int(year)
                d["total_days"] = _num(r.get("total_days"), "Total days")
                if d["total_days"] is None or d["total_days"] > 366:
                    raise ValueError("Total days: 0 to 366")
                d["used_days"] = _num(r.get("used_days"), "Days used") or 0.0
                d["carried_days"] = _num(r.get("carried_days"), "Carried over") or 0.0
                if d["used_days"] > d["total_days"] + 366 or d["carried_days"] > d["total_days"]:
                    raise ValueError("Carried over can't be more than the total")
                key = (code, d["leave_type"], d["year"])
                d["_summary"] = f"{code}: {d['leave_type']} {d['year']}, {d['total_days']:g} days, {d['used_days']:g} used"
            elif kind in ("ytd", "ytd_jm"):                     # 28 P; §83 Jamaica
                mv = r.get("month")
                if isinstance(mv, (date, datetime)):
                    d["year"], d["month"] = mv.year, mv.month
                else:
                    m = re.fullmatch(r"(\d{4})-(\d{1,2})", _s(mv)[:7])
                    if not (m and 1 <= int(m.group(2)) <= 12):
                        raise ValueError("Month: YYYY-MM, e.g. 2026-04")
                    d["year"], d["month"] = int(m.group(1)), int(m.group(2))
                jm = emp is not None and _at_jamaica(db, emp)
                if kind == "ytd_jm":
                    if emp is not None and not jm:
                        raise ValueError("Employee code: this person is not at a Jamaican company (use The year so "
                                         "far for India)")
                    if (d["year"], d["month"]) > (date.today().year, date.today().month):
                        raise ValueError("Month: a month the old payroll has paid, not a later one")
                    d.update(_jm_month(r))
                    d["_summary"] = (f"{code}: {d['year']}-{d['month']:02d} gross {d['gross']:,.2f}, "
                                     f"PAYE {d['paye']:,.2f}, NIS {d['nis_employee']:,.2f}")
                else:
                    if jm:
                        raise ValueError("Employee code: this person is at a Jamaican company: use The year so far, "
                                         "Jamaica")
                    for f in ("gross", "basic", "hra", "pf", "esi", "pt", "tds"):
                        v = _num(r.get(f), f.upper() if len(f) <= 4 else f.title())
                        if v is not None and v < 0:
                            raise ValueError(f"{f}: 0 or more")
                        d[f] = round(v or 0.0, 2)
                    if d["gross"] <= 0:
                        raise ValueError("Gross: more than 0")
                    d["_summary"] = f"{code}: {d['year']}-{d['month']:02d} gross {d['gross']:,.2f}, TDS {d['tds']:,.2f}"
                key = (code, d["year"], d["month"])
                from app.models.payroll import PayrollRecord
                if emp is not None and db.query(PayrollRecord.id).filter(
                        PayrollRecord.employee_id == emp.id, PayrollRecord.year == d["year"],
                        PayrollRecord.month == d["month"]).first():
                    raise ValueError("Month: this month has a payslip in this HRMS already")
            elif kind == "loans":
                d["kind"] = _choice(r.get("kind"), ("loan", "advance"), "Kind") or "advance"
                d["balance"] = _num(r.get("balance"), "Balance")
                d["instalment"] = _num(r.get("instalment"), "Instalment")
                if not d["balance"]:
                    raise ValueError("Balance: more than 0")
                if not d["instalment"] or d["instalment"] > d["balance"]:
                    raise ValueError("Instalment: more than 0, and not more than the balance")
                m = re.fullmatch(r"(\d{4})-(\d{1,2})", _s(r.get("start"))[:7]) if not isinstance(r.get("start"), (date, datetime)) else None
                if isinstance(r.get("start"), (date, datetime)):
                    d["start_year"], d["start_month"] = r["start"].year, r["start"].month
                elif m and 1 <= int(m.group(2)) <= 12:
                    d["start_year"], d["start_month"] = int(m.group(1)), int(m.group(2))
                else:
                    raise ValueError("First recovery month: YYYY-MM, e.g. 2026-12")
                d["reason"] = (_s(r.get("reason")) or "Opening balance")[:300]
                key = (code, d["kind"], d["start_year"], d["start_month"], d["balance"])
                d["_summary"] = f"{code}: {d['kind']} {d['balance']:,.2f}, {d['instalment']:,.2f} a month from {d['start_year']}-{d['start_month']:02d}"
            else:
                d["kind"] = _choice(r.get("kind"), tuple(ALLOWANCE_LABELS), "Allowance")
                if d["kind"] is None:
                    raise ValueError("Allowance: required")
                d["amount"] = _num(r.get("amount"), "Amount")
                if not d["amount"]:
                    raise ValueError("Amount: more than 0")
                d["effective_from"] = _date(r.get("effective_from"), "From")
                if d["effective_from"] is None:
                    raise ValueError("From: required")
                key = (code, d["kind"], d["effective_from"])
                d["_summary"] = f"{code}: {d['kind']} {d['amount']:,.2f} from {d['effective_from']}"
        except ValueError as e:
            col = str(e).split(":")[0].strip().lower().replace(" ", "_")
            col = {"first_recovery_month": "start", "from": "effective_from", "allowance": "kind",
                   "carried_over": "carried_days", "days_used": "used_days"}.get(col, col)
            plan.err(n, col, str(e))
            continue
        if key in seen:
            plan.err(n, "employee_code", f"Same as row {seen[key]}")
            continue
        seen[key] = n
        if len(plan.errors) == before:
            plan.items.append((n, "create", d))
    # Existing rows are updated, not duplicated
    for i, (n, action, d) in enumerate(plan.items):
        e = d["employee"]
        if kind == "leave_balances":
            hit = db.query(LeaveBalance.id).filter(LeaveBalance.employee_id == e.id, LeaveBalance.year == d["year"],
                                                   LeaveBalance.leave_type == d["leave_type"]).first()
        elif kind in ("ytd", "ytd_jm"):
            from app.models.payroll import YtdFigure
            hit = db.query(YtdFigure.id).filter(YtdFigure.employee_id == e.id, YtdFigure.year == d["year"],
                                                YtdFigure.month == d["month"]).first()
        elif kind == "loans":
            hit = db.query(EmployeeLoan.id).filter(EmployeeLoan.employee_id == e.id, EmployeeLoan.kind == d["kind"],
                                                   EmployeeLoan.start_year == d["start_year"],
                                                   EmployeeLoan.start_month == d["start_month"],
                                                   EmployeeLoan.amount == d["balance"],
                                                   EmployeeLoan.status == "active").first()
        else:
            hit = db.query(EmployeeAllowance.id).filter(EmployeeAllowance.employee_id == e.id,
                                                        EmployeeAllowance.kind == d["kind"],
                                                        EmployeeAllowance.effective_from == d["effective_from"]).first()
        if hit:
            plan.items[i] = (n, "update", {**d, "_id": hit[0]})


# ─────────────────────────────────────────────────────────────── saving

def temp_password() -> str:
    """12 characters, no look-alikes (0/O, 1/l/I), at least a letter and a digit."""
    letters, digits = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ", "23456789"
    while True:
        p = "".join(secrets.choice(letters + digits) for _ in range(12))
        if any(c in digits for c in p) and any(c in letters for c in p):
            return p


def _hash_many(passwords: list[str]) -> list[str]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda p: pwd_context.hash(p, rounds=TEMP_PASSWORD_ROUNDS), passwords))


def _internal_email(code: str, taken: set) -> str:
    local = re.sub(r"[^a-z0-9]+", "-", code.lower()).strip("-") or "employee"
    email, i = f"{local}@{NO_EMAIL_DOMAIN}", 2
    while email in taken:
        email, i = f"{local}-{i}@{NO_EMAIL_DOMAIN}", i + 1
    taken.add(email)
    return email


def _structure_cells(db: Session, plan, n, r, d, existing, basis, bad, field_) -> None:
    """26 D: a new person on a salary structure, given a CTC: their monthly salary is the gross worked out."""
    name, raw = _s(r.get("salary_structure")), r.get("ctc")
    if not name and not _s(raw):
        return
    if existing is not None:
        bad(n, "salary_structure", "For people already here, set the structure on their page (Salary)")
        return
    if not name:
        bad(n, "salary_structure", "Name the salary structure the CTC is on")
        return
    from app.models.salary import SalaryStructure
    from app.services import salary_structure
    s = (db.query(SalaryStructure).filter(SalaryStructure.name.ilike(name), SalaryStructure.is_active == True)  # noqa: E712
         .first())
    if s is None:
        bad(n, "salary_structure", f"No salary structure called '{name}' (Salary structures)")
        return
    ctc = field_("ctc", lambda: _num(raw, "CTC"))
    if not ctc:
        bad(n, "ctc", "The CTC a year")
        return
    site = d.get("site")
    try:
        gross, _ = salary_structure.offer_pay(db, s.id, ctc, site.id if site is not None else None, basis)
    except HTTPException as e:
        detail = e.detail[0]["msg"] if isinstance(e.detail, list) else str(e.detail)
        bad(n, "ctc", detail)
        return
    d["monthly_salary"], d["_structure_id"] = gross, s.id


def apply(db: Session, plan: Plan, by_id: int) -> dict:
    """Save the plan's good rows (one transaction). Returns counts and, for new
    accounts, [{code, name, login, password}] for the one-time login sheet."""
    if plan.kind == "employees":
        out = _apply_employees(db, plan, by_id)
        from app.services import payroll_checks                 # Phase 5: new rows wait for Payroll's check
        out["payroll_checks"] = payroll_checks.open_many(db, out.get("new_ids") or [], "import", [by_id])
        return out
    if plan.kind == "assets":                     # Phase 14 C
        from app.services import assets
        return assets.import_apply(db, plan, by_id)
    created = updated = 0
    for n, action, d in plan.items:
        e = d["employee"]
        if plan.kind == "leave_balances":
            row = db.get(LeaveBalance, d["_id"]) if action == "update" else LeaveBalance(
                employee_id=e.id, leave_type=d["leave_type"], year=d["year"])
            row.total_days, row.used_days, row.carried_days = d["total_days"], d["used_days"], d["carried_days"]
            row.lop_days = row.lop_days or 0
        elif plan.kind == "ytd":                           # 28 P
            from app.models.payroll import YtdFigure
            row = db.get(YtdFigure, d["_id"]) if action == "update" else YtdFigure(
                employee_id=e.id, year=d["year"], month=d["month"], created_by=by_id)
            for f in ("gross", "basic", "hra", "pf", "esi", "pt", "tds"):
                setattr(row, f, d[f])
            row.source = "import"
        elif plan.kind == "ytd_jm":                        # §83
            from app.models.payroll import YtdFigure
            row = db.get(YtdFigure, d["_id"]) if action == "update" else YtdFigure(
                employee_id=e.id, year=d["year"], month=d["month"], created_by=by_id)
            row.gross, row.social_items, row.source = d["gross"], d["social_items"], "import"
        elif plan.kind == "loans":
            row = db.get(EmployeeLoan, d["_id"]) if action == "update" else EmployeeLoan(
                employee_id=e.id, kind=d["kind"], amount=d["balance"], start_year=d["start_year"],
                start_month=d["start_month"], status="active", created_by=by_id)
            row.instalment, row.reason = d["instalment"], d["reason"]
        else:
            row = db.get(EmployeeAllowance, d["_id"]) if action == "update" else EmployeeAllowance(
                employee_id=e.id, kind=d["kind"], effective_from=d["effective_from"])
            row.amount = d["amount"]
        if action == "create":
            db.add(row)
            created += 1
        else:
            updated += 1
    db.flush()
    return {"created": created, "updated": updated, "credentials": []}


AUDIT_FIELDS = ("name", "email", "employee_code", "role", "employment_type", "pay_basis", "monthly_salary",
                "pay_rate", "phone", "designation", "department", "nationality", "skill_grade", "device_user_id",
                "language", "location_id", "division_id", "line_id", "agency_id", "join_date", "reporting_manager_id",
                "outdoor", "ramadan_hours", "multi_site")


def _audit_view(e: Employee) -> dict:
    out = {}
    for k in AUDIT_FIELDS:
        v = getattr(e, k, None)
        v = getattr(v, "value", v)
        out[k] = v.isoformat() if hasattr(v, "isoformat") else (float(v) if k in ("monthly_salary", "pay_rate") and v is not None else v)
    return out


def _apply_employees(db: Session, plan: Plan, by_id: int | None = None) -> dict:
    from app.services import job_changes
    taken = {e for (e,) in db.query(Employee.email).execution_options(skip_scope=True)}
    new = [(n, d) for n, a, d in plan.items if a == "create"]
    passwords = [temp_password() for _ in new]
    hashes = _hash_many(passwords)
    by_code: dict[str, Employee] = {}
    credentials, created, updated = [], 0, 0
    today = date.today()
    from app.services import org_scope
    scoped_site = org_scope.first_site_id(db)    # an HR Head of some companies: their first site
    for (n, d), pw, hashed in zip(new, passwords, hashes):
        email = d["email"] or _internal_email(d["code"], taken)
        e = Employee(name=d["name"], email=email, hashed_password=hashed, role=d["role"] or "employee",
                     employee_code=d["code"], must_change_password=True, is_active=True,
                     employment_type=d["employment_type"] or "full_time", pay_basis=d["pay_basis"] or "monthly",
                     monthly_salary=d["monthly_salary"] or 0.0, outdoor=bool(d["outdoor"]),
                     ramadan_hours=bool(d["ramadan_hours"]), multi_site=bool(d["multi_site"]))
        _set_fields(e, d)
        if e.location_id is None and scoped_site and scoped_site > 0:
            e.location_id = scoped_site
        db.add(e)
        by_code[d["code"]] = e
        credentials.append({"code": d["code"], "name": d["name"], "login": d["email"] or d["code"],
                            "password": pw, "_d": d})
        created += 1
    before: dict[int, tuple[dict, dict]] = {}
    for n, a, d in plan.items:
        if a != "update":
            continue
        e = d["existing"]
        before[e.id] = (_audit_view(e), job_changes.snapshot(e))
        if d["name"]:
            e.name = d["name"]
        if d["email"]:
            e.email = d["email"]
        e.employee_code = d["code"]
        for k in ("role", "employment_type", "pay_basis"):
            if d.get(k):
                setattr(e, k, d[k])
        if d["monthly_salary"] is not None:
            e.monthly_salary = d["monthly_salary"]
        for k in ("outdoor", "ramadan_hours", "multi_site"):
            if d.get(k) is not None:
                setattr(e, k, d[k])
        _set_fields(e, d)
        by_code[d["code"]] = e
        updated += 1
    db.flush()
    # The second pass: managers (possibly new in this file), departments, shifts, statutory
    known = {**{e.employee_code: e for e in db.query(Employee).execution_options(skip_scope=True)
                .filter(Employee.employee_code.isnot(None))}, **by_code}
    for n, a, d in plan.items:
        e = by_code[d["code"]]
        if d.get("manager_code"):
            e.reporting_manager_id = known[d["manager_code"]].id
        if d.get("department"):
            department_service.assign_by_name(db, e, d["department"], commit=False, create=False)
        if d.get("shift") is not None:
            start = d["join_date"] if a == "create" and d["join_date"] else today
            current = (db.query(ShiftAssignment).filter(ShiftAssignment.employee_id == e.id)
                       .order_by(ShiftAssignment.start_date.desc()).first()) if a == "update" else None
            if current is None or current.shift_id != d["shift"].id:
                db.add(ShiftAssignment(employee_id=e.id, shift_id=d["shift"].id, start_date=start))
        if d.get("statutory"):
            st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == e.id).first()
            if st is None:
                st = EmployeeStatutory(employee_id=e.id)
                db.add(st)
            for k, v in d["statutory"].items():
                setattr(st, k, v)
        if a == "create" and d.get("_structure_id"):                           # 26 D: from the joining month
            from app.models.salary import EmployeeStructure
            on = d["join_date"] or today
            db.add(EmployeeStructure(employee_id=e.id, structure_id=d["_structure_id"], from_year=on.year,
                                     from_month=on.month, overrides={}, note="Bulk import"))
        if a == "create":                                   # probation from the joining day, as Add Employee does
            from app.services import probation
            try:
                probation.start_for_new_hire(db, e, commit=False)
            except HTTPException:
                pass
    db.flush()
    changes = []                                    # one audit line and job history entry per person changed
    for e in {d["existing"].id: d["existing"] for n, a, d in plan.items if a == "update"}.values():
        old, job_old = before[e.id]
        now = _audit_view(e)
        diff = {k: {"from": old[k], "to": now[k]} for k in AUDIT_FIELDS if old[k] != now[k]}
        if diff:
            changes.append({"id": e.id, "name": e.name, "changes": diff})
        jc = job_changes.record_edit(db, e, job_old, by_id)
        if jc is not None:
            jc.reason = "Bulk import"
    db.flush()
    for c in credentials:
        c.pop("_d")
    new_ids = [by_code[c["code"]].id for c in credentials]
    updated_ids = [by_code[d["code"]].id for n, a, d in plan.items if a == "update"]
    return {"created": created, "updated": updated, "credentials": credentials, "new_ids": new_ids,
            "updated_ids": updated_ids, "changes": changes}


def _set_fields(e: Employee, d: dict) -> None:
    """The optional fields a row sets (blank = leave as it is)."""
    for k in ("phone", "designation", "pay_rate", "nationality", "skill_grade", "device_user_id", "language"):
        if d.get(k) is not None:
            setattr(e, k, d[k])
    if d.get("site") is not None:
        e.location_id = d["site"].id
    if d.get("division") is not None:
        e.division_id = d["division"].id
    if d.get("line") is not None:
        e.line_id = d["line"].id
    if d.get("agency") is not None:
        e.agency_id = d["agency"].id
    if d.get("join_date") is not None:
        e.join_date = datetime.combine(d["join_date"], datetime.min.time())
    if d.get("custom"):                                       # Phase 10 B: merged over what is there
        e.custom = {**(e.custom or {}), **d["custom"]}


def credentials_sheet(rows: list[dict]) -> bytes:
    book = excel.Book()
    book.sheet("Logins", ["Employee code", "Name", "Sign in with", "Temporary password"],
               [[r["code"], r["name"], r["login"], r["password"]] for r in rows],
               note="Give each person their row. They must choose their own password at the first sign-in. "
                    "Keep this sheet safe and destroy it afterwards.")
    return book.bytes()


# ─────────────────────────────────────────────────────────────── face photos

PHOTO_EXT = (".jpg", ".jpeg", ".png")
MAX_ZIP_BYTES = 300 * 1024 * 1024
MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_PHOTOS = 20000


def zip_photos(data: bytes) -> dict[str, list[tuple[str, bytes, str]]]:
    """{file code: [(file name, bytes, content type)]}: E1023.jpg, E1023_2.jpg, E1023 (2).jpg."""
    if len(data) > MAX_ZIP_BYTES:
        raise ImportError_("The ZIP is larger than 300 MB: split it")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportError_("This is not a ZIP file")
    out: dict[str, list] = {}
    total = 0
    for info in z.infolist():
        name = info.filename.replace("\\", "/").split("/")[-1]
        if info.is_dir() or not name or name.startswith(".") or "__MACOSX" in info.filename:
            continue
        if not name.lower().endswith(PHOTO_EXT):
            continue
        if info.file_size > MAX_PHOTO_BYTES:
            out.setdefault("!" + name, []).append((name, b"", "too-big"))
            continue
        total += info.file_size
        if total > MAX_ZIP_BYTES * 2 or sum(len(v) for v in out.values()) >= MAX_PHOTOS:
            raise ImportError_("Too many photos or too large once unzipped: split the ZIP")
        stem = name.rsplit(".", 1)[0].strip()
        code = re.sub(r"(\s*\(\d+\)|_\d+)$", "", stem).strip().upper()
        ext = name.rsplit(".", 1)[1].lower()
        out.setdefault(code, []).append((name, z.read(info), "image/png" if ext == "png" else "image/jpeg"))
    if not out:
        raise ImportError_("No .jpg or .png photos in the ZIP")
    return out


def run_face_batch(batch_id: int, groups: dict, replace: bool) -> None:
    """In the background: each person's photos to the face model; the batch shows progress."""
    from app.core.database import SessionLocal
    from app.models.imports import ImportBatch
    from app.services import face_model
    db = SessionLocal()
    try:
        b = db.get(ImportBatch, batch_id)
        codes = {e.employee_code: e for e in db.query(Employee).execution_options(skip_scope=True)
                 .filter(Employee.employee_code.isnot(None))}
        results, done, ok = [], 0, 0
        for code, photos in sorted(groups.items()):
            emp = codes.get(code)
            if code.startswith("!"):
                results.append({"code": "", "name": "", "file": code[1:], "status": "failed",
                                "message": "Photo larger than 8 MB"})
            elif emp is None:
                results.append({"code": code, "name": "", "status": "failed",
                                "message": f"No employee with code {code}"})
            elif not emp.is_active:
                results.append({"code": code, "name": emp.name, "status": "skipped", "message": "Inactive employee"})
            else:
                try:
                    r = face_model.register(db, emp.email, emp.name, photos, replace)
                    ok += 1
                    note = f"{len(photos)} photo(s)" + ("; 3 or more give better recognition" if len(photos) < 3 else "")
                    if r.get("samples_added") is not None:
                        note += f"; {r['samples_added']} sample(s) added"
                    results.append({"code": code, "name": emp.name, "status": "enrolled", "message": note})
                except face_model.FaceModelError as err:
                    results.append({"code": code, "name": emp.name, "status": "failed", "message": str(err.detail)})
                except Exception as err:                      # one bad photo must not stop the rest
                    results.append({"code": code, "name": emp.name, "status": "failed", "message": str(err)[:200]})
            done += 1
            if done % 5 == 0 or done == len(groups):
                b.progress_done, b.results = done, list(results)
                db.commit()
        b.status, b.finished_at = "done", datetime.utcnow()
        b.created_count = ok
        b.skipped_count = sum(1 for r in results if r["status"] != "enrolled")
        b.results, b.progress_done = results, done
        db.commit()
    except Exception as err:
        db.rollback()
        b = db.get(ImportBatch, batch_id)
        if b is not None:
            b.status, b.finished_at = "failed", datetime.utcnow()
            b.errors = [{"row": 0, "column": "", "message": str(err)[:300]}]
            db.commit()
    finally:
        db.close()
