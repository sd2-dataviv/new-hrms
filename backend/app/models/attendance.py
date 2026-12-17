from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import relationship

from app.core.database import Base

# Office hours 10:00-19:00; a check-in after 10:30 (office local time) is late.
LATE_THRESHOLD_HOUR   = 10
LATE_THRESHOLD_MINUTE = 30
HALF_DAY_MINUTES      = 240   # < 4 hrs active → half day
OVERTIME_THRESHOLD    = 540   # > 9 hrs active → overtime kicks in

# Daily punch windows (IST, 24-hour) for face detections (attendance_webhook):
#   first sighting of the day      → check-in  (login_time), at any time
#   LUNCH_START .. LUNCH_END       → lunch     (lunch_time, first in window)
#   from CHECKOUT_START onward     → checkout  (logout_time, latest of the day)
LUNCH_START_HOUR    = 12
LUNCH_END_HOUR      = 15
CHECKOUT_START_HOUR = 17

# The weekly off, as date.weekday() numbers (Monday = 0 ... Sunday = 6).
# Only Sunday: Saturday is a working day.
WEEKEND_DAYS = (6,)


def is_weekend_day(day) -> bool:
    return day.weekday() in WEEKEND_DAYS


class AttendanceLog(Base):
    __tablename__ = "attendance_logs"
    # Load test (Stage 2): a day / a period for everyone, and one person's day or month
    __table_args__ = (Index("ix_attendance_logs_date", "date"),
                      Index("ix_attendance_logs_employee_date", "employee_id", "date"))

    id               = Column(Integer, primary_key=True, index=True)
    employee_id      = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    date             = Column(Date, nullable=False)
    login_time       = Column(DateTime)   # check-in  (first punch of the day)
    lunch_time       = Column(DateTime)   # lunch     (punch during the lunch window)
    logout_time      = Column(DateTime)   # check-out (last punch of the day)
    active_minutes   = Column(Integer, default=0)
    idle_minutes     = Column(Integer, default=0)
    apps_used        = Column(JSON)
    is_late          = Column(Boolean, default=False)
    is_half_day      = Column(Boolean, default=False)
    overtime_minutes = Column(Integer, default=0)
    is_weekend       = Column(Boolean, default=False)
    is_holiday       = Column(Boolean, default=False)
    # Time worked from the day's in/out punch pairs, breaks taken off
    # (attendance_punch.worked_from_punches). Null when the day has no closed
    # in/out pair, or after an HR edit: then check-out minus check-in counts.
    worked_minutes   = Column(Integer, nullable=True)

    employee = relationship("Employee", back_populates="attendance_logs")

    @property
    def employee_name(self) -> str | None:
        return self.employee.name if self.employee else None

    @property
    def employee_email(self) -> str | None:
        return self.employee.email if self.employee else None

    @property
    def status(self) -> str:
        """Human-readable day status derived from the flags/punches."""
        if self.is_holiday:
            return "holiday"
        if self.is_weekend:
            return "weekend"
        if not self.login_time:
            return "absent"
        if self.is_half_day:
            return "half_day"
        if self.is_late:
            return "late"
        return "present"


# What a punch was, and where it came from.
PUNCH_KINDS   = ("in", "out", "break_start", "break_end", "sighting")
PUNCH_SOURCES = ("selfie", "camera", "manual", "agent", "kiosk", "web")   # web: 45 C button punch
# Why a punch is flagged (flag_codes, comma-separated): its own TimeGuard rule each.
FLAG_CODES = ("geofence", "clock", "other_site", "liveness", "induction", "network")   # network: 45 C   # induction: Phase 11 D


class AttendancePunch(Base):
    """One punch, as it happened: every in / out / break and every face
    sighting, with where it was made. attendance_logs keeps the day summary
    (first in, lunch, last out, worked minutes) that statuses, reports and
    payroll read; this table is the evidence behind it.

    Times are the employee's location's local wall-clock time, like the log.
    lat / lng / accuracy_m are what the phone reported; distance_m and
    inside_geofence are judged against the employee's location's geofence at
    punch time (null when there was no GPS or no geofence).
    """
    __tablename__ = "attendance_punches"

    id              = Column(Integer, primary_key=True, index=True)
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    log_id          = Column(Integer, ForeignKey("attendance_logs.id", ondelete="CASCADE"), nullable=False, index=True)
    punched_at      = Column(DateTime, nullable=False)
    kind            = Column(String(12), nullable=False)
    source          = Column(String(10), nullable=False)
    location_id     = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    lat             = Column(Float, nullable=True)
    lng             = Column(Float, nullable=True)
    accuracy_m      = Column(Float, nullable=True)
    distance_m      = Column(Float, nullable=True)
    inside_geofence = Column(Boolean, nullable=True)
    face_score      = Column(Float, nullable=True)
    flagged         = Column(Boolean, nullable=False, default=False)
    flag_reason     = Column(String(200), nullable=True)
    device_id       = Column(String(100), nullable=True)
    client_uuid     = Column(String(64), nullable=True, unique=True)   # one punch per id (retries, offline sync)
    flag_codes      = Column(String(60), nullable=True)     # FLAG_CODES behind `flagged`; null = geofence (pre-Phase 4)
    # Offline punches (Phase 4): taken without a connection, sent later.
    offline         = Column(Boolean, nullable=False, default=False)
    captured_at     = Column(DateTime(timezone=True), nullable=True)   # when it was taken (UTC), device clock corrected
    clock_skew_s    = Column(Integer, nullable=True)        # server clock minus the device's when it was sent
    liveness_score  = Column(Float, nullable=True)          # the face model's "real person" score; null = not checked
    kiosk_id        = Column(Integer, ForeignKey("kiosk_devices.id", ondelete="SET NULL"), nullable=True)
    # Phase 7 A: which camera or machine, and the face picture kept as proof (deleted after the retention)
    camera_id       = Column(Integer, ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    biometric_id    = Column(Integer, ForeignKey("biometric_devices.id", ondelete="SET NULL"), nullable=True)
    photo_path      = Column(String(400), nullable=True)
    # 2026-11-24: what this punch did to the day when it came: check_in / check_out / lunch / present (a camera
    # seeing someone already in) / break_start / break_end. Null for punches older than this column.
    outcome         = Column(String(12), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)   # received (UTC)

    log = relationship("AttendanceLog", back_populates="punches")


AttendanceLog.punches = relationship(
    AttendancePunch, back_populates="log", order_by=AttendancePunch.punched_at, cascade="all, delete-orphan",
)
