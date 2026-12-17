"""47 A: a working day with no punch is not always absent.

Before a day becomes "absent", two signals are checked (in this order):

  office network   they signed in to HR Manager from one of their site's office addresses (locations.office_ips)
                   during the shift: present, via "office_network" (paid)
  camera down      an entry (or both-way) camera / machine at their site was offline during the shift:
                   "needs_check" (paid or not by the company's needs_check_pay rule) until HR or the
                   employee settles it (a correction, a leave, or HR marks it)

Signals(db).check(emp, loc, day, policy) gives (status, via, note) or None; the data is read once, on the
first day that needs it, for the whole range.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.services.location_service import on_office_network

NEEDS_CHECK = "needs_check"
OFFICE_NETWORK = "office_network"
LOGIN_EARLY = timedelta(hours=2)      # a sign-in shortly before the shift counts
_UTC = ZoneInfo("UTC")


class Signals:
    def __init__(self, db: Session, employee_ids, start: date, end: date):
        self.db, self.ids, self.start, self.end = db, list(employee_ids), start, end
        self._logins: dict[int, list] | None = None
        self._outages: dict[int, list] | None = None

    def _span(self) -> tuple[datetime, datetime]:
        return (datetime.combine(self.start, datetime.min.time()) - timedelta(hours=16),
                datetime.combine(self.end, datetime.max.time()) + timedelta(hours=16))

    def logins(self) -> dict[int, list]:
        if self._logins is None:
            from app.models.security import LoginEvent
            lo, hi = self._span()
            self._logins = {}
            for emp_id, at, ip in (self.db.query(LoginEvent.employee_id, LoginEvent.at, LoginEvent.ip_address)
                                   .filter(LoginEvent.ok == True, LoginEvent.employee_id.in_(self.ids or [-1]),  # noqa: E712
                                           LoginEvent.at >= lo, LoginEvent.at <= hi)):
                self._logins.setdefault(emp_id, []).append((at, ip))
        return self._logins

    def outages(self) -> dict[int, list]:
        """{site id: [(start, end or None, device name)]} for entry / both-way devices (UTC)."""
        if self._outages is None:
            from app.models.device import BiometricDevice, Camera, DeviceOutage
            lo, hi = self._span()
            self._outages = {}
            rows = (self.db.query(DeviceOutage).execution_options(skip_scope=True)
                    .filter(DeviceOutage.location_id.isnot(None), DeviceOutage.started_at <= hi,
                            (DeviceOutage.ended_at.is_(None)) | (DeviceOutage.ended_at >= lo)).all())
            for o in rows:
                dev = (self.db.get(Camera, o.camera_id) if o.camera_id
                       else self.db.get(BiometricDevice, o.biometric_id) if o.biometric_id else None)
                if dev is None or (dev.direction or "both") not in ("entry", "both"):
                    continue
                name = getattr(dev, "name", None) or getattr(dev, "serial", None) or "A device"
                self._outages.setdefault(o.location_id, []).append((o.started_at, o.ended_at, name))
        return self._outages

    def check(self, emp_id: int, loc, day: date, policy) -> tuple[str, str | None, str] | None:
        """(status, via, note) for a day that would be absent, else None."""
        if loc is None:
            return None
        tz = ZoneInfo(loc.timezone or "Asia/Kolkata")

        def utc(local: datetime) -> datetime:
            return local.replace(tzinfo=tz).astimezone(_UTC).replace(tzinfo=None)

        def local(u: datetime) -> datetime:
            return u.replace(tzinfo=_UTC).astimezone(tz).replace(tzinfo=None)

        s_local, e_local = policy.at(day, policy.start), policy.ends_at(day)
        s, e = utc(s_local), utc(e_local)
        ips = getattr(loc, "office_ips", None) or []
        if ips:
            for at, ip in self.logins().get(emp_id, ()):
                if s - LOGIN_EARLY <= at <= e and on_office_network(ip, ips):
                    return "present", OFFICE_NETWORK, f"Signed in from the office network at {local(at):%H:%M}"
        now = datetime.utcnow()
        for o_s, o_e, name in self.outages().get(loc.id, ()):
            end = o_e or now
            if o_s < e and end > s:
                a, b = local(max(o_s, s)), local(min(end, e))
                return NEEDS_CHECK, None, f"{name} was offline {a:%H:%M}–{b:%H:%M}"
        return None


def tell_needs_check(db: Session, today: date) -> dict:
    """Mornings: each person whose yesterday is "Needs Check" is asked to confirm it (correction or leave).
    {"people": n}."""
    from app.models.employee import Employee
    from app.services import attendance_status
    from app.services.notification_service import notify
    day = today - timedelta(days=1)
    staff = db.query(Employee).execution_options(skip_scope=True).filter(Employee.is_active == True).all()  # noqa: E712
    if not staff:
        return {"people": 0}
    told = 0
    for emp_id, st in attendance_status.statuses_for_day(db, staff, day).items():
        if st.status != NEEDS_CHECK:
            continue
        notify(db, emp_id, title=f"Please confirm {day:%a %d %b}",
               message=f"We couldn't see you that day ({st.note}). Ask for a correction if you worked, "
                       "or apply for leave.", category="attendance", link="/attendance", commit=False)
        told += 1
    db.commit()
    return {"people": told}
