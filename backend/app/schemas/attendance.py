import re
from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class AttendanceLogCreate(BaseModel):
    employee_name:     Optional[str] = None  # for logging convenience; not stored in DB
    employee_id:    int
    date:           date
    login_time:     Optional[datetime] = None
    lunch_time:     Optional[datetime] = None
    logout_time:    Optional[datetime] = None
    active_minutes: int = Field(0, ge=0, le=1440)
    idle_minutes:   int = Field(0, ge=0, le=1440)
    apps_used:      Optional[Any] = None
    is_holiday:     bool = False   # only flag that can be set manually; rest are auto-calculated
    replace:        bool = False   # 37 A2: HR overwrites a day that already has times


class AttendanceLogResponse(BaseModel):
    id:               int
    employee_name:    Optional[str] = None  # resolved from the related Employee
    employee_email:   Optional[str] = None  # resolved from the related Employee
    employee_id:      int
    date:             date
    login_time:       Optional[datetime] = None
    lunch_time:       Optional[datetime] = None
    logout_time:      Optional[datetime] = None
    active_minutes:   int
    idle_minutes:     int
    apps_used:        Optional[Any] = None
    is_late:          bool = False
    is_half_day:      bool = False
    overtime_minutes: int = 0
    is_weekend:       bool = False
    is_holiday:       bool = False
    status:           Optional[str] = None  # derived: present / late / half_day / absent / weekend / holiday

    model_config = {"from_attributes": True}


class AttendanceSummary(BaseModel):

    employee_id:         int
    employee_name:       str
    employee_email:      str
    total_days:          int
    total_active_minutes: int
    total_idle_minutes:  int
    productivity_score:  float


class MonthlyAttendanceReport(BaseModel):
    employee_id:          int
    employee_name:        str
    employee_email:       str
    month:                int
    year:                 int
    working_days:         int    # weekdays in month minus holidays
    present_days:         int
    absent_days:          int
    late_count:           int
    half_days:            int
    overtime_hours:       float
    holiday_count:        int
    weekend_days:         int
    attendance_percentage: float  # present days / working days elapsed so far
    # Approved leave days (earned leave is paid leave; loss-of-pay days are unpaid).
    # A half-day leave counts 0.5.
    sick_leave_days:      float = 0
    casual_leave_days:    float = 0
    paid_leave_days:      float = 0
    unpaid_leave_days:    float = 0
    leave_days:           float = 0
    leave_by_type:        dict[str, float] = {}   # 38 B: days by leave type code (its unpaid days too)
    wfh_days:             int = 0
    no_punch_days:        int = 0          # 45 E: fixed salary, a working day without a punch (paid)
    needs_check_days:     int = 0          # 47 A: no punch while the site's camera was down
    office_network_days:  int = 0          # 47 A: present by an office-network sign-in
    elapsed_days:         int = 0       # 42: working days so far (the percentage's base)


class AttendanceDayEdit(BaseModel):
    """HR correction of one employee-day. Times are 24-hour "HH:MM" in the
    employee's office local time; null (or empty) clears that punch."""
    employee_id: int
    date:        date
    login_time:  Optional[str] = None
    lunch_time:  Optional[str] = None
    logout_time: Optional[str] = None

    @field_validator("login_time", "lunch_time", "logout_time")
    @classmethod
    def validate_hhmm(cls, v):
        if v is None or v.strip() == "":
            return None
        v = v.strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("Use 24-hour HH:MM, e.g. 09:30 or 18:05")
        return v
