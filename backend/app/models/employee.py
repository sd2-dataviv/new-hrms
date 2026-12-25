from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, event
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base

# Phase 8 A: workers without an email get <code>@this as an internal id. ".internal" is
# reserved for private use (ICANN 2024): nothing is ever delivered there.
NO_EMAIL_DOMAIN = "no-email.hrms.internal"


class Employee(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)

    # `department_id` is the source of truth. `department` is a denormalised
    # copy of the department NAME, kept in sync by department_service so the
    # existing analytics group-bys and filters keep working without a join.
    #
    # The invariant — department == department_ref.name — is maintained in
    # exactly one place (department_service.assign). Do not write `department`
    # directly; use that, or the two will drift and the analytics will quietly
    # disagree with the org chart.
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True, index=True)
    department = Column(String(100))

    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True, index=True)
    designation = Column(String(100))
    monthly_salary = Column(Float, default=0.0)
    role = Column(String(20), nullable=False, default="employee")
    is_active = Column(Boolean, default=True)
    # Phase 11 D: the real joining day (midnight), typed by HR, from the import sheet or set by
    # the Day-1 hire. Blank = not known: payroll pays the whole month (no pro rata).
    join_date = Column(DateTime, nullable=True)
    phone = Column(String(20), nullable=True)
    employment_type = Column(
        String(20),
        nullable=False,
        default="full_time",
    )
    reporting_manager_id = Column(Integer, ForeignKey("employees.id"), nullable=True, index=True)   # index: load test (Stage 2)
    profile_complete = Column(Boolean, default=False)
    # Set while an HR-access request (login page "Request access") awaits an
    # HR Head's decision; cleared on approve or reject. Distinguishes a pending
    # request from an HR Head who was simply deactivated.
    access_requested_at = Column(DateTime, nullable=True)
    # Office whose timezone this person's attendance is kept in. NULL = the
    # default location (see location_service.location_for).
    location_id = Column(Integer, ForeignKey("locations.id"), nullable=True, index=True)
    # Contract staff (Phase 5): the agency that supplies them, and how they are
    # paid: "monthly" (monthly_salary, by day), "daily" or "hourly" (pay_rate).
    agency_id = Column(Integer, ForeignKey("agencies.id", ondelete="SET NULL"), nullable=True, index=True)
    pay_basis = Column(String(10), nullable=False, default="monthly")
    pay_rate  = Column(Float, nullable=True)
    # Phase 6 A: the business unit within their entity (the entity comes from their site)
    division_id = Column(Integer, ForeignKey("divisions.id", ondelete="SET NULL"), nullable=True, index=True)
    # Phase 6 B: the minimum-wage skill grade (unskilled / semi_skilled / skilled / highly_skilled)
    skill_grade = Column(String(20), nullable=True)
    # Phase 6 C: nationality (GOSI / GPSSA, Emiratisation / Nitaqat), the summer midday ban, Ramadan hours
    nationality   = Column(String(2), nullable=True)
    outdoor       = Column(Boolean, nullable=False, default=False)
    ramadan_hours = Column(Boolean, nullable=False, default=False)
    # Phase 7 A: the user number enrolled on biometric machines; may punch at other sites' cameras
    device_user_id = Column(String(20), nullable=True, unique=True, index=True)
    multi_site     = Column(Boolean, nullable=False, default=False)
    # Phase 7 C: the language of their own screens (en / hi / ar); null = the browser's choice
    language       = Column(String(5), nullable=True)
    # Phase 7 B: said yes to WhatsApp / SMS messages (WhatsApp requires the person's consent)
    whatsapp_opt_in    = Column(Boolean, nullable=False, default=False)
    whatsapp_opt_in_at = Column(DateTime, nullable=True)
    # 34 E1: phone (web push) notifications on / off
    push_enabled       = Column(Boolean, nullable=False, default=True, server_default="true")
    # Phase 7 D: their production line (line staffing)
    line_id = Column(Integer, ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True, index=True)
    # Phase 8 A: the factory's own number for the person (sign-in with it when there's
    # no email), and a temporary password that must be changed at the first sign-in
    employee_code        = Column(String(30), nullable=True, unique=True, index=True)
    must_change_password = Column(Boolean, nullable=False, default=False)
    # Phase 10 B: {custom field key: value}. JSONB on Postgres: plain JSON can't be compared,
    # which breaks SELECT DISTINCT over employees (payroll runs, scoped lists).
    custom               = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=True)
    # Phase 12: probation / confirmed / notice / exited; the probation's last day; the day confirmed
    employment_status       = Column(String(20), nullable=False, default="confirmed", server_default="confirmed")
    # Phase 13: the last working day (set when an exit is approved): payroll pays nothing after it
    last_working_day        = Column(Date, nullable=True)
    # Phase 14 F: the person's address and emergency contact (from pre-boarding; changed by request),
    # and whether colleagues see their phone in the directory
    # JSONB on Postgres like `custom`: plain JSON has no "=" and breaks SELECT DISTINCT over employees (payroll run)
    address                 = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=True)   # {line, city, state, pin, country}
    emergency_contact       = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=True)   # {name, relation, phone}
    directory_show_phone    = Column(Boolean, nullable=False, default=False)
    board_hidden            = Column(Boolean, nullable=False, default=False)   # 43 C: "A Colleague" on boards
    # the profile photo (stored file name, encrypted) and when it was set; not used for face attendance
    photo_path              = Column(String(80), nullable=True)
    photo_at                = Column(DateTime, nullable=True)
    probation_end           = Column(Date, nullable=True)
    confirmed_on            = Column(Date, nullable=True)
    probation_extended_days = Column(Integer, nullable=False, default=0, server_default="0")
    # Phase 15 D: the pay grade (band) they are in; set by a job change (compa-ratio = pay / the band's mid)
    grade_id                = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True, index=True)
    # Phase 16 B: the date of birth (from pre-boarding, editable by HR; the feed shows only the day and month)
    # and whether the person's birthday / work anniversary is posted in the feed (their own switches)
    date_of_birth           = Column(Date, nullable=True)
    gender                  = Column(String(10), nullable=True)        # 28 J: female / male / other (PT only)
    show_birthday           = Column(Boolean, nullable=False, default=True)
    show_work_anniversary   = Column(Boolean, nullable=False, default=True)
    # Phase 17 C: the kind of HR access of an HR user (role "admin"): null / "full" = full HR,
    # "assistant" (no pay, bank, tax), "payroll" (no reviews, helpdesk), "auditor" (reads only)
    hr_role                 = Column(String(12), nullable=True)
    # Roadmap 28 K: the custom HR role (hr_role "custom"); null = the built-in hr_role
    hr_access_role_id       = Column(Integer, ForeignKey("hr_access_roles.id", ondelete="RESTRICT"), nullable=True)
    # §66 phase 6: "scim" when the identity provider's groups gave the HR role (they may take it away again)
    role_source             = Column(String(6), nullable=False, default="manual")
    # Roadmap 18 D: when the person proved they receive mail / messages there (a right one-time code).
    # Cleared whenever the address or number changes (the listener below), whoever changes it.
    email_verified_at       = Column(DateTime, nullable=True)
    phone_verified_at       = Column(DateTime, nullable=True)
    # Roadmap 20: invited with a "set your password" link and no password yet: can't sign in until set
    password_pending_at     = Column(DateTime, nullable=True)
    # Roadmap 33: the site where this person keeps the gate (a guard); null = no gate duty
    gate_location_id        = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)

    @property
    def has_email(self) -> bool:
        return not (self.email or "").lower().endswith("@" + NO_EMAIL_DOMAIN)

    attendance_logs = relationship("AttendanceLog", back_populates="employee")
    payroll_records = relationship("PayrollRecord", back_populates="employee", foreign_keys="PayrollRecord.employee_id")
    leave_requests  = relationship("LeaveRequest", foreign_keys="LeaveRequest.employee_id", back_populates="employee")
    leave_balances  = relationship("LeaveBalance", back_populates="employee")
    reporting_manager = relationship("Employee", remote_side="Employee.id", foreign_keys=[reporting_manager_id])
    hr_access_role  = relationship("HRAccessRole", foreign_keys=[hr_access_role_id])
    department_ref = relationship("Department", foreign_keys=[department_id])
    team           = relationship("Team", foreign_keys=[team_id])
    location       = relationship("Location", foreign_keys=[location_id])
    agency         = relationship("Agency", foreign_keys=[agency_id])


def _digits(v) -> str:
    return "".join(ch for ch in str(v or "") if ch.isdigit())


def _real(v) -> bool:
    from sqlalchemy.orm.base import NEVER_SET, NO_VALUE
    return v is not NEVER_SET and v is not NO_VALUE and v is not None


@event.listens_for(Employee.email, "set")
def _email_changed(target, value, oldvalue, initiator):
    """Roadmap 18 D: a new email is not verified (HR edit, bulk import, SCIM, anonymising, ...)."""
    if _real(oldvalue) and (value or "").strip().lower() != (oldvalue or "").strip().lower():
        target.email_verified_at = None


@event.listens_for(Employee.phone, "set")
def _phone_changed(target, value, oldvalue, initiator):
    """Roadmap 18 D: a new phone number (14 F approval, HR edit, import, SCIM) is not verified."""
    if _real(oldvalue) and _digits(value)[-9:] != _digits(oldvalue)[-9:]:
        target.phone_verified_at = None


# Phase 15 D: pay_grades (grade_id's table) and job_changes are registered wherever Employee is
import app.models.job  # noqa: E402,F401
