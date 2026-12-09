import re
from datetime import date, datetime
from enum import Enum
from typing import Literal, Optional, Union

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.langs import Lang


class RoleEnum(str, Enum):
    # "admin" is shown in the UI as "HR Head".
    admin = "admin"
    manager = "manager"
    employee = "employee"


class EmploymentTypeEnum(str, Enum):
    full_time = "full_time"
    part_time = "part_time"
    contract = "contract"
    intern = "intern"


def _validate_phone(v: Optional[str]) -> Optional[str]:
    if v is None or v.strip() == "":
        return None
    cleaned = re.sub(r"[\s\-\(\)]", "", v.strip())
    if not re.fullmatch(r"\+?[0-9]{7,15}", cleaned):
        raise ValueError("Invalid phone number — use digits only, 7–15 characters (e.g. +919876543210)")
    return cleaned


def _validate_email(v: Optional[str]) -> Optional[str]:
    if v is None or v.strip() == "":
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v.strip()):
        raise ValueError("Enter a valid email address (name@company.com)")
    return v.strip()


MAX_MONTHLY_SALARY = 10_000_000          # 37 B3: 1 crore a month
JOIN_EARLIEST = date(1950, 1, 1)
JOIN_AHEAD_DAYS = 180


def check_salary(v):
    if v is not None and v < 0:
        raise ValueError("Monthly salary cannot be negative")
    if v is not None and v > MAX_MONTHLY_SALARY:
        raise ValueError(f"Monthly salary looks wrong: more than {MAX_MONTHLY_SALARY:,} a month")
    return v


def check_join_date(v):
    from datetime import timedelta
    if v is not None and not (JOIN_EARLIEST <= v <= date.today() + timedelta(days=JOIN_AHEAD_DAYS)):
        raise ValueError(f"Joining date must be between {JOIN_EARLIEST.year} and {JOIN_AHEAD_DAYS} days from today")
    return v


def check_person_name(v):
    if v is None:
        return v
    v = v.strip()
    if not v:
        raise ValueError("Name cannot be empty")
    if "<" in v or ">" in v:
        raise ValueError("Name can't contain < or >")
    return check_plain(v)


FORMULA_START = ("=", "+", "-", "@", chr(9), chr(13))


def check_plain(v):
    """39 BUG-04: text that a spreadsheet would run as a formula is refused."""
    if isinstance(v, str) and v.lstrip(" ").startswith(FORMULA_START):
        raise ValueError("Can't start with = + - @ (a spreadsheet would run it as a formula)")
    return v


CODE_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_/.")


def _clean_code(v):
    """Phase 8 A: an employee code, upper case; letters, digits and - _ / . only."""
    if v is None:
        return None
    v = str(v).strip().upper()
    if not v:
        return None
    if not set(v) <= CODE_CHARS or "@" in v:
        raise ValueError("Employee code: letters, digits and - _ / . only")
    return v


class EmployeeCreate(BaseModel):
    name: str = Field(max_length=100)
    email: EmailStr
    password: Optional[str] = None      # roadmap 20: none with invite=true
    invite: bool = False                # roadmap 20: email a "set your password" link instead
    department: Optional[str] = Field(None, max_length=100)
    designation: Optional[str] = Field(None, max_length=100)
    monthly_salary: float = 0.0
    role: RoleEnum = RoleEnum.employee
    phone: Optional[str] = None
    employment_type: EmploymentTypeEnum = EmploymentTypeEnum.full_time
    reporting_manager_id: Optional[int] = None
    location_id: Optional[int] = None   # None = the default location
    # Contract staff: the agency, and "monthly" (monthly_salary) / "daily" / "hourly" (pay_rate)
    agency_id: Optional[int] = None
    pay_basis: Literal["monthly", "daily", "hourly", "piece", "stipend", "unpaid"] = "monthly"
    pay_rate: Optional[float] = Field(None, ge=0, le=MAX_MONTHLY_SALARY)
    division_id: Optional[int] = None   # a business unit of their site's entity
    skill_grade: Optional[Literal["unskilled", "semi_skilled", "skilled", "highly_skilled"]] = None
    join_date: Optional[date] = None    # date of joining (gratuity); default today
    nationality: Optional[str] = Field(None, min_length=2, max_length=2)   # ISO country (Phase 6 C)
    outdoor: bool = False               # outdoor work: the summer midday ban applies
    ramadan_hours: bool = False         # shorter Ramadan hours (where the entity applies them to marked staff)
    device_user_id: Optional[str] = Field(None, max_length=20)   # Phase 7 A: the number on biometric machines
    multi_site: bool = False            # may punch at other sites' cameras / machines without a flag
    line_id: Optional[int] = None   # Phase 7 D (create): their production line
    employee_code: Optional[str] = Field(None, max_length=30)   # Phase 8 A
    custom: Optional[dict] = None   # Phase 10 B: {custom field key: value}

    @field_validator("employee_code")
    @classmethod
    def clean_code(cls, v):
        return _clean_code(v)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        return _validate_phone(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v):
        from app.services.login_security import check_password   # Phase 17 A: 10+ characters, not a common one
        return check_password(v) if v is not None else None

    @field_validator("monthly_salary")
    @classmethod
    def validate_salary(cls, v):
        return check_salary(v)

    @field_validator("nationality")
    @classmethod
    def upper_nat(cls, v):
        if v and not re.fullmatch(r"[A-Za-z]{2}", v):
            raise ValueError("A 2-letter country code, e.g. IN")
        return v.upper() if v else v

    @field_validator("name")
    @classmethod
    def validate_name(cls, v):
        return check_person_name(v)

    @field_validator("designation")
    @classmethod
    def validate_designation(cls, v):
        return check_plain(v)

    @field_validator("join_date")
    @classmethod
    def validate_join(cls, v):
        return check_join_date(v)


class EmployeeUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    department: Optional[str] = Field(None, max_length=100)
    designation: Optional[str] = Field(None, max_length=100)
    monthly_salary: Optional[float] = None
    role: Optional[RoleEnum] = None
    is_active: Optional[bool] = None
    phone: Optional[str] = None
    employment_type: Optional[EmploymentTypeEnum] = None
    reporting_manager_id: Optional[int] = None
    profile_complete: Optional[bool] = None
    location_id: Optional[int] = None   # null = the default location
    agency_id: Optional[int] = None     # null = not agency staff
    pay_basis: Optional[Literal["monthly", "daily", "hourly", "piece", "stipend", "unpaid"]] = None
    pay_rate: Optional[float] = Field(None, ge=0, le=MAX_MONTHLY_SALARY)
    division_id: Optional[int] = None
    skill_grade: Optional[Literal["unskilled", "semi_skilled", "skilled", "highly_skilled"]] = None
    join_date: Optional[date] = None
    nationality: Optional[str] = Field(None, min_length=2, max_length=2)
    outdoor: Optional[bool] = None
    ramadan_hours: Optional[bool] = None
    device_user_id: Optional[str] = Field(None, max_length=20)
    multi_site: Optional[bool] = None
    language: Optional[Lang] = None    # Phase 7 C; the employee may set their own
    whatsapp_opt_in: Optional[bool] = None                   # Phase 7 B: the employee's own yes / no
    line_id: Optional[int] = None                            # Phase 7 D: their production line
    employee_code: Optional[str] = Field(None, max_length=30)  # Phase 8 A (HR)
    custom: Optional[dict] = None                              # Phase 10 B: only the keys sent change; null removes
    date_of_birth: Optional[date] = None                       # Phase 16 B (HR); null clears it
    gender: Optional[Literal["female", "male", "other"]] = None   # 28 J (HR): used only for PT
    # Phase 17 C: the HR sub-role of an HR user (full HR only; nobody changes their own); null = full HR
    hr_role: Optional[str] = Field(None, pattern=r"^(full|assistant|payroll|auditor|custom:\d{1,9})$")  # 28 K
    version: Optional[str] = Field(None, max_length=64)   # 37 A5: like If-Match (the record_version read)
    email: Optional[str] = Field(None, max_length=100)    # 37 B3: refused when changed (use Change email)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v):
        return check_person_name(v)

    @field_validator("designation")
    @classmethod
    def validate_designation(cls, v):
        return check_plain(v)

    @field_validator("join_date")
    @classmethod
    def validate_join(cls, v):
        return check_join_date(v)

    @field_validator("date_of_birth")
    @classmethod
    def check_dob(cls, v):
        if v is not None and not (date(1900, 1, 1) <= v <= date.today()):
            raise ValueError("A date of birth in the past")
        if v is not None and (date.today() - v).days < 14 * 365:
            raise ValueError("Check the year of birth: they would be under 14")
        return v

    @field_validator("employee_code")
    @classmethod
    def clean_code(cls, v):
        return _clean_code(v)

    @field_validator("nationality")
    @classmethod
    def upper_nat(cls, v):
        if v and not re.fullmatch(r"[A-Za-z]{2}", v):
            raise ValueError("A 2-letter country code, e.g. IN")
        return v.upper() if v else v

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        return _validate_phone(v)

    @field_validator("monthly_salary")
    @classmethod
    def validate_salary(cls, v):
        return check_salary(v)


class EmployeeResponse(BaseModel):
    id: int
    name: str
    email: str
    department: Optional[str] = None
    designation: Optional[str] = None
    monthly_salary: Union[float, str, None] = 0.0   # Phase 17 C: "••••" when masked
    role: str
    is_active: bool
    phone: Optional[str] = None
    employment_type: str = "full_time"
    reporting_manager_id: Optional[int] = None
    profile_complete: bool = False
    location_id: Optional[int] = None
    agency_id: Optional[int] = None
    pay_basis: str = "monthly"
    pay_rate: Union[float, str, None] = None
    division_id: Optional[int] = None
    skill_grade: Optional[str] = None
    join_date: Optional[datetime] = None
    nationality: Optional[str] = None
    outdoor: bool = False
    ramadan_hours: bool = False
    device_user_id: Optional[str] = None
    multi_site: bool = False
    language: Optional[str] = None
    whatsapp_opt_in: bool = False
    line_id: Optional[int] = None
    employee_code: Optional[str] = None   # Phase 8 A
    has_email: bool = True                # False: no real email; `email` is an internal id, not to show
    must_change_password: bool = False
    version: Optional[str] = None         # Phase 10 A: send it back as If-Match when editing
    custom: Optional[dict] = None         # Phase 10 B: custom field values
    employment_status: Optional[str] = None   # Phase 12: probation / confirmed / notice / exited
    probation_end: Optional[date] = None
    confirmed_on: Optional[date] = None
    entity_id: Optional[int] = None       # through their site (filled in by the router)
    currency: Optional[str] = None
    date_of_birth: Union[date, str, None] = None      # Phase 16 B: HR and the person themselves (the feed shows day and month only)
    gender: Optional[str] = None                      # 28 J
    show_birthday: bool = True
    show_work_anniversary: bool = True
    hr_role: Optional[str] = None             # Phase 17 C: HR users: full / assistant / payroll / auditor / custom:<id>
    hr_role_label: Optional[str] = None       # 28 K: the built-in label or the custom role's name
    masked_fields: Optional[list[str]] = None  # Phase 17 C: the fields shown masked ("••••") to this viewer
    email_verified_at: Optional[datetime] = None   # roadmap 18 D: a right code proved the email / phone
    password_pending_at: Optional[datetime] = None  # roadmap 20: invited, the password not set yet
    phone_verified_at: Optional[datetime] = None
    warnings: Optional[list[str]] = None       # roadmap 18 C: e.g. an email outside the company domains
    invite: Optional[dict] = None              # roadmap 20: {emailed, url (when not emailed), expires_at}

    model_config = {"from_attributes": True}
