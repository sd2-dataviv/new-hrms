from datetime import date, datetime, time
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class LeaveRequestCreate(BaseModel):
    employee_id: Optional[int] = None     # HR or the manager filing for someone; none = yourself
    leave_type: str
    start_date: date
    end_date: date
    reason: Optional[str] = None
    # A half-day leave: one day, "first" or "second" half of the shift; uses 0.5 day
    half_day: Optional[Literal["first", "second"]] = None
    # A short leave ("short"): the hours off on that one day
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    # 38 C: the event's day (delivery, death ...), the shorter entitlement, HR going past a rule
    event_date: Optional[date] = None
    reduced_reason: Optional[Literal["third_child", "adoption", "commissioning"]] = None
    override_reason: Optional[str] = Field(None, max_length=300)

    @field_validator("leave_type")
    @classmethod
    def validate_leave_type(cls, v: str) -> str:
        v = (v or "").strip().lower()          # 38 A: the router checks it against the leave types
        if not v or len(v) > 20:
            raise ValueError("Pick a leave type")
        return v

    @field_validator("end_date")
    @classmethod
    def end_after_start(cls, v: date, info) -> date:
        start = info.data.get("start_date")
        if start and v < start:
            raise ValueError("end_date must be >= start_date")
        return v

    @field_validator("half_day")
    @classmethod
    def half_day_is_one_day(cls, v, info):
        if v and info.data.get("start_date") != info.data.get("end_date"):
            raise ValueError("A half-day leave is for one day: start_date and end_date must be the same")
        if v and info.data.get("leave_type") == "short":
            raise ValueError("A short leave is in hours; it has no half day")
        return v

    @field_validator("end_time")
    @classmethod
    def short_is_one_day(cls, v, info):
        if info.data.get("leave_type") == "short" and info.data.get("start_date") != info.data.get("end_date"):
            raise ValueError("A short leave is for one day: start_date and end_date must be the same")
        return v


class LeaveRequestResponse(BaseModel):
    id: int
    employee_id: int
    employee_name: Optional[str] = None   # resolved from the related Employee
    employee_email: Optional[str] = None  # resolved from the related Employee
    leave_type: str
    start_date: date
    end_date: date
    days_requested: float
    half_day: Optional[str] = None
    start_time: Optional[time] = None      # short leave
    end_time: Optional[time] = None
    hours: Optional[float] = None
    manager_approved_by: Optional[int] = None   # pending_hr: the manager approved, HR still has to
    manager_approved_at: Optional[datetime] = None
    is_lop: bool
    lop_days: float
    status: str
    reason: Optional[str]
    approved_by: Optional[int]
    decision_note: Optional[str] = None    # Phase 11 D: why it was rejected
    cancelled_by: Optional[int] = None     # 37 A1
    cancelled_at: Optional[datetime] = None
    cancel_note: Optional[str] = None
    event_date: Optional[date] = None      # 38 C
    reduced_reason: Optional[str] = None
    eligibility: Optional[dict] = None     # {"warnings": [...], "override": {...}}
    created_at: datetime

    model_config = {"from_attributes": True}


class LeaveBalanceResponse(BaseModel):
    id: int
    employee_id: int
    leave_type: str
    year: int
    total_days: float
    used_days: float
    lop_days: float
    remaining_days: float
    carried_days: float = 0      # brought from last year (part of total_days)

    model_config = {"from_attributes": True}

    @classmethod
    def from_orm_with_remaining(cls, obj) -> "LeaveBalanceResponse":
        remaining = max(0, obj.total_days - obj.used_days)
        return cls(
            id=obj.id,
            employee_id=obj.employee_id,
            leave_type=obj.leave_type,
            year=obj.year,
            total_days=obj.total_days,
            used_days=obj.used_days,
            lop_days=obj.lop_days,
            remaining_days=remaining,
            carried_days=obj.carried_days or 0,
        )


class CompOffClaimIn(BaseModel):
    worked_date: date
    reason: Optional[str] = None


class DecisionIn(BaseModel):
    note: Optional[str] = None


class YearEndIn(BaseModel):
    year: int       # the new year: unused days of year - 1 carry into it
