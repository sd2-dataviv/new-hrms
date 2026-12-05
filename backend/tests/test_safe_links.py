"""Go-live Stage 3: notification links are plain in-app paths only (open redirect: "//host", "/\\host").

    pytest tests/test_safe_links.py -v
"""
import pytest

from app.models.notification import Notification
from app.services.notification_service import notify, safe_link
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
BS = chr(92)


@pytest.mark.parametrize("link,ok", [
    ("/leaves", True), ("/inbox?kind=leave", True),
    ("//evil.example", False), ("/" + BS + "evil.example", False), ("https://evil.example", False),
    ("/a" + chr(10) + "b", False), ("", False), (None, False), ("leaves", False),
])
def test_safe_link(link, ok):
    assert (safe_link(link) is not None) is ok


def test_a_notification_never_stores_an_outside_link(db):
    alice = make_employee(db, "Alice")
    notify(db, alice.id, title="Hi", link="/" + BS + "evil.example")
    notify(db, alice.id, title="Ok", link="/leaves")
    links = {n.title: n.link for n in db.query(Notification).filter_by(employee_id=alice.id)}
    assert links == {"Hi": None, "Ok": "/leaves"}
