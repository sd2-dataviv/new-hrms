"""
When was an offline punch really taken?

The phone stamps a punch with its own clock when it is taken (captured_at)
and again when it finally sends it (sent_at). The phone's clock may be wrong,
by accident or on purpose, but it is wrong by the same amount both times, so

    skew      = server time on arrival - sent_at
    real time = captured_at + skew

(the time on the network is ignored: seconds, against a window of hours). A
skew over CLOCK_FLAG_S flags the punch ("device clock off by 2 h 05 m"). The
real time must not be in the future (MAX_FUTURE) nor older than the offline
window (settings.OFFLINE_PUNCH_HOURS, 48 h by default).
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app.core.config import settings
from app.services import location_service

MAX_FUTURE = timedelta(minutes=2)
CLOCK_FLAG_S = 5 * 60


@dataclass
class Capture:
    at: datetime                 # aware UTC, device clock corrected
    skew_s: int
    flags: list = field(default_factory=list)


def parse_time(value: str, name: str) -> datetime:
    try:
        t = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, f"{name} must be an ISO 8601 time, e.g. 2026-11-11T09:05:00+05:30")
    if t.tzinfo is None:
        raise HTTPException(422, f"{name} needs its UTC offset (…Z or …+05:30)")
    return t


def _span(seconds: int) -> str:
    seconds = abs(seconds)
    h, m = divmod(round(seconds / 60), 60)
    return f"{h} h {m:02d} m" if h else f"{m} min"


def window() -> timedelta:
    return timedelta(hours=max(1, settings.OFFLINE_PUNCH_HOURS))


def resolve(captured_at: str, sent_at: str | None, now: datetime | None = None) -> Capture:
    """The corrected time of an offline punch, or 422 when it can't be accepted."""
    now = now or location_service.utc_now()
    captured = parse_time(captured_at, "captured_at")
    skew_s = 0
    if sent_at:
        skew_s = int((now - parse_time(sent_at, "sent_at")).total_seconds())
    at = (captured + timedelta(seconds=skew_s)).astimezone(timezone.utc)
    if at > now + MAX_FUTURE:
        raise HTTPException(422, "This punch is dated in the future. Check the phone's date and time.")
    hours = window().total_seconds() / 3600
    if at < now - window():
        raise HTTPException(422, f"This punch was taken more than {hours:.0f} hours ago, so it can't be sent any more. "
                                 "Ask for a correction of that day instead.")
    flags = []
    if abs(skew_s) > CLOCK_FLAG_S:
        flags.append(("clock", f"Device clock off by {_span(skew_s)}"))
    return Capture(at=at, skew_s=skew_s, flags=flags)
