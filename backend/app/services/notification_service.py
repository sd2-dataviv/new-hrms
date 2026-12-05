"""Creating notifications.

Kept in a service rather than inline in routers so that any module which
changes something an employee cares about — leave decisions, task assignment,
document publication — notifies the same way, and so notification failures can
never break the operation that triggered them.
"""

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.notification import Notification
from app.services import push


def safe_link(link: str | None) -> str | None:
    """Go-live Stage 3: an in-app path only. "//host" and "/" + backslash + "host" are other sites in a
    browser (and the react-router 6 open-redirect advisory), so anything but a plain "/path" is dropped."""
    if not link or not isinstance(link, str):
        return None
    link = link.strip()
    if (not link.startswith("/") or link.startswith("//") or chr(92) in link
            or any(c in link for c in (chr(13), chr(10), chr(9))) or len(link) > 300):
        return None
    return link


def notify(
    db: Session,
    employee_id: int,
    title: str,
    message: str | None = None,
    category: str = "general",
    link: str | None = None,
    created_by: int | None = None,
    commit: bool = True,
    event: str | None = None,
    params: dict | None = None,
) -> Notification | None:
    """Send one notification. Never raises — a failed notification must not
    roll back the leave approval (or whatever) that prompted it.
    `event` + `params`: a worker whose language is Hindi / Arabic gets the event's text in it (stage 7)."""
    try:
        given = title
        if event:
            from app.services import messaging
            title, message = messaging.in_app(db, employee_id, event, title, message, params or {})
        n = Notification(
            employee_id=employee_id,
            title=title,
            message=message,
            category=category,
            link=safe_link(link),
            created_by=created_by,
        )
        db.add(n)
        # 34 E1: the chosen events also go to the person's phone, after the commit
        push.queue(db, employee_id, event, category, title, message, n.link, localized=title != given)
        if commit:
            db.commit()
            db.refresh(n)
        return n
    except Exception:
        db.rollback()
        return None


def broadcast(
    db: Session,
    title: str,
    message: str | None = None,
    category: str = "announcement",
    link: str | None = None,
    created_by: int | None = None,
    department: str | None = None,
    location_id: int | None = None,
) -> int:
    """Notify every active employee, optionally scoped to one department.

    Returns the number of rows written. One row per recipient rather than a
    shared row + read-receipts table: it keeps every read path a simple
    `employee_id == me` filter, which is exactly the property that makes
    cross-employee leakage hard to introduce later.
    """
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if department:
        q = q.filter(Employee.department == department)
    if location_id:
        from app.models.location import Location
        loc = db.get(Location, location_id)
        if loc is not None and loc.is_default:     # no site set = the default site
            q = q.filter((Employee.location_id == location_id) | (Employee.location_id.is_(None)))
        else:
            q = q.filter(Employee.location_id == location_id)

    recipients = q.all()
    for emp in recipients:
        db.add(Notification(
            employee_id=emp.id,
            title=title,
            message=message,
            category=category,
            link=safe_link(link),
            created_by=created_by,
        ))
    db.commit()
    return len(recipients)
