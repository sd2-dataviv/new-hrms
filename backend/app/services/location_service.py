"""
Which timezone an employee's attendance is kept in, and "now" in it.

An employee's location is employees.location_id when it points at an active
location, otherwise the default location. If no default row exists (fresh DB
before the migration's seed), FALLBACK_TIMEZONE is used, which is what the
system hard-coded before locations existed.

Punch times are stored as naive local wall-clock time of that location, so
now_in() returns a naive datetime too.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.location import Location

FALLBACK_TIMEZONE = "Asia/Kolkata"


def utc_now() -> datetime:
    """The one clock read; tests pin it."""
    return datetime.now(timezone.utc)


def now_in(tz_name: str) -> datetime:
    """Current wall-clock time in `tz_name`, naive (as punches are stored)."""
    return local_time(utc_now(), tz_name)


def local_time(instant: datetime, tz_name: str) -> datetime:
    """A timezone-aware `instant` as wall-clock time in `tz_name`, naive."""
    return instant.astimezone(ZoneInfo(tz_name)).replace(tzinfo=None)


def is_valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def timezone_names() -> list[str]:
    return sorted(available_timezones())


def default_location(db: Session) -> Location | None:
    return db.query(Location).filter(Location.is_default == True, Location.is_active == True).first()  # noqa: E712


def location_for(db: Session, employee: Employee, default: Location | None = None) -> Location | None:
    """The employee's location, or the default one. `default` saves a query in loops."""
    loc = employee.location
    if loc is not None and loc.is_active:
        return loc
    return default if default is not None else default_location(db)


def timezone_for(db: Session, employee: Employee, default: Location | None = None) -> str:
    loc = location_for(db, employee, default)
    return loc.timezone if loc is not None else FALLBACK_TIMEZONE


def joining_today(tz: str | None = None):
    """Roadmap 22: the joining day of a record made now (self-registration, SSO, the camera, the AI
    assistant): today at midnight, in `tz` (default FALLBACK_TIMEZONE), as employees.join_date stores it."""
    from datetime import datetime as _dt
    return _dt.combine(now_in(tz or FALLBACK_TIMEZONE).date(), _dt.min.time())


def on_office_network(ip: str | None, allowed) -> bool:
    """45 C: the caller's address is one of the site's office addresses (an address or a CIDR range)."""
    import ipaddress
    try:
        a = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return False
    for item in allowed or []:
        try:
            if a in ipaddress.ip_network(str(item).strip(), strict=False):
                return True
        except ValueError:
            continue
    return False
