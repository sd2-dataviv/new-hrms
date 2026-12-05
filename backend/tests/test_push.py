"""Roadmap 34 E1: web push. Devices (subscribe / unsubscribe), the person's switch, which notifications push and
in which language, 404 / 410 drops a device, a push problem never breaks the notification. pywebpush is faked.

    pytest tests/test_push.py -v
"""
import base64
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.app_setting import AppSetting
from app.models.notification import Notification
from app.models.push import PushSubscription
from app.routers import push as push_router
from app.services import push
from app.services.notification_service import notify
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

P256 = base64.urlsafe_b64encode(b"\x04" + b"k" * 64).rstrip(b"=").decode()
AUTH = base64.urlsafe_b64encode(b"a" * 16).rstrip(b"=").decode()
FCM = "https://fcm.googleapis.com/fcm/send/device-"


class Fake:
    """Stands in for pywebpush.webpush: records each call."""
    def __init__(self):
        self.calls = []

    def __call__(self, **kw):
        self.calls.append(kw)


def _http_error(status):
    e = Exception(f"Push failed: {status}")
    e.response = SimpleNamespace(status_code=status)
    return e


@pytest.fixture
def spawned(monkeypatch):
    out = []
    monkeypatch.setattr(push, "_spawn", lambda items, bind=None: out.extend(items))
    return out


def device(db, emp, n=1):
    return push.subscribe(db, emp, f"{FCM}{emp.id}-{n}", P256, AUTH, "Chrome on Android")


def sent(fake):
    return [json.loads(c["data"]) for c in fake.calls]


def test_subscribe_and_unsubscribe(db):
    ravi, sita = make_employee(db, "Ravi"), make_employee(db, "Sita")
    ravi.push_enabled = False
    db.commit()
    s = device(db, ravi)
    assert s.employee_id == ravi.id and ravi.push_enabled and s.user_agent == "Chrome on Android"
    assert db.query(PushSubscription).count() == 1
    # the same browser signed in as someone else moves to them
    push.subscribe(db, sita, s.endpoint, P256, AUTH)
    assert db.query(PushSubscription).one().employee_id == sita.id
    for bad in ("http://fcm.googleapis.com/x", "https://evil.example.com/push", "https://fcm.googleapis.com.evil.com/x",
                "https://10.0.0.5/push", "https://fcm.googleapis.com:8443/x"):
        with pytest.raises(ValueError):
            push.subscribe(db, ravi, bad, P256, AUTH)
    with pytest.raises(ValueError):
        push.subscribe(db, ravi, f"{FCM}x", "short", AUTH)
    assert push.unsubscribe(db, ravi, s.endpoint) == 0          # not ravi's any more
    assert push.unsubscribe(db, sita, s.endpoint) == 1
    assert db.query(PushSubscription).count() == 0


def test_the_api(db):
    ravi = make_employee(db, "Ravi")
    req = SimpleNamespace(headers={"user-agent": "Safari on iPhone"})
    body = push_router.SubscribeIn(endpoint="https://web.push.apple.com/abc", keys={"p256dh": P256, "auth": AUTH})
    out = push_router.subscribe(body, req, db, ravi)
    assert out["enabled"] and len(out["devices"]) == 1 and out["devices"][0]["user_agent"] == "Safari on iPhone"
    assert out["public_key"] and len(base64.urlsafe_b64decode(out["public_key"] + "==")) == 65
    with pytest.raises(HTTPException) as e:
        push_router.subscribe(push_router.SubscribeIn(endpoint="https://evil.example.com/x", keys={"p256dh": P256, "auth": AUTH}),
                              req, db, ravi)
    assert e.value.status_code == 422
    assert push_router.set_push(push_router.SwitchIn(enabled=False), db, ravi)["enabled"] is False
    # the app re-syncing its device does not turn the switch back on
    push_router.subscribe(push_router.SubscribeIn(endpoint="https://web.push.apple.com/abc", keys={"p256dh": P256, "auth": AUTH},
                                                  sync=True), req, db, ravi)
    assert ravi.push_enabled is False
    with pytest.raises(HTTPException) as e:
        push_router.test_push(db, ravi)
    assert e.value.status_code == 409
    assert push_router.unsubscribe(push_router.EndpointIn(endpoint="https://web.push.apple.com/abc"), db, ravi)["devices"] == []


def test_vapid_keys_made_once_and_sealed(db, monkeypatch):
    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
    pub, priv = push.vapid_keys(db)
    assert push.vapid_keys(db) == (pub, priv)
    row = db.get(AppSetting, push.VAPID_KEY)
    assert priv not in row.value and pub in row.value


def test_the_switch(db, spawned):
    ravi = make_employee(db, "Ravi")
    device(db, ravi)
    push.set_enabled(db, ravi, False)
    notify(db, ravi.id, "Payslip ready: 11/2026", "Your payslip for the month is final.", category="payroll",
           link="/payroll", event="payslip_ready", params={"month": "11/2026", "net": "INR 1.00"})
    fake = Fake()
    assert push.send_many(db, spawned, webpush=fake)["sent"] == 0 and not fake.calls
    push.set_enabled(db, ravi, True)
    assert push.send_many(db, spawned, webpush=fake)["sent"] == 1
    assert sent(fake)[0] == {"title": "Payslip ready: 11/2026", "body": "Your payslip for the month is final.",
                             "url": "/payroll"}


def test_events_push_in_the_persons_language(db, spawned):
    ravi, amal, john = make_employee(db, "Ravi"), make_employee(db, "Amal"), make_employee(db, "John")
    ravi.language, amal.language = "hi", "ar"
    db.commit()
    for e in (ravi, amal, john):
        device(db, e)
    notify(db, ravi.id, "Leave approved", "Your casual leave from 2026-12-01 to 2026-12-01 was approved.",
           category="leave", link="/leaves", event="leave_approved", params={"kind": "casual", "dates": "1 Dec"})
    notify(db, amal.id, "Waiting for your approval", "Ravi's leave has waited 26 h.", category="approval", link="/inbox")
    notify(db, john.id, "Overtime awaiting approval", "Ravi asks for 2 h overtime on 03 Dec", category="attendance",
           link="/compliance?tab=overtime", event="approval_waiting")
    notify(db, ravi.id, "Visitor at the gate", "Mr Shah is at the gate.", category="gate", link="/gate",
           event="visitor_at_gate", params={"visitor": "Mr Shah"})
    notify(db, john.id, "Training due", "Fire safety is due on 10 Dec.", category="general", link="/learning",
           event="training_due")
    # learning writes its own text in the person's language
    notify(db, ravi.id, "ट्रेनिंग: अग्नि सुरक्षा", "आख़िरी तारीख़ 10 दिस॰", category="task", link="/learning/7",
           event="training_due")
    assert [i["key"] for i in spawned] == ["leave_decided", "approval_waiting", "approval_waiting", "visitor_at_gate",
                                           "training_due", "training_due"]
    fake = Fake()
    assert push.send_many(db, spawned, webpush=fake)["sent"] == 6
    by = {c["subscription_info"]["endpoint"]: [] for c in fake.calls}
    for c in fake.calls:
        by[c["subscription_info"]["endpoint"]].append(json.loads(c["data"]))
    hi, ar, en = by[f"{FCM}{ravi.id}-1"], by[f"{FCM}{amal.id}-1"], by[f"{FCM}{john.id}-1"]
    assert hi[0]["title"] == "छुट्टी मंज़ूर" and "मंज़ूर" in hi[0]["body"] and hi[0]["lang"] == "hi" and hi[0]["url"] == "/leaves"
    assert ar[0] == {"title": "بانتظار موافقتك", "body": "هناك طلب بانتظارك. افتحه لتقرر.", "url": "/inbox",
                     "lang": "ar", "dir": "rtl"}
    assert en[0]["title"] == "Overtime awaiting approval" and en[1]["title"] == "Training due"
    assert hi[1]["title"] == "गेट पर आपसे मिलने कोई आया है"
    assert hi[2] == {"title": "ट्रेनिंग: अग्नि सुरक्षा", "body": "आख़िरी तारीख़ 10 दिस॰", "url": "/learning/7", "lang": "hi"}
    visitor = [c for c in fake.calls if c["subscription_info"]["endpoint"] == f"{FCM}{ravi.id}-1"][1]
    assert visitor["ttl"] == 900 and visitor["headers"]["Urgency"] == "high"
    assert all(c["vapid_private_key"] and c["vapid_claims"]["sub"] for c in fake.calls)


def test_410_drops_the_device_and_other_errors_count(db, spawned):
    ravi = make_employee(db, "Ravi")
    gone, flaky = device(db, ravi, 1), device(db, ravi, 2)
    items = [{"employee_id": ravi.id, "key": "test", "title": "", "body": "", "url": "/"}]

    def answer(**kw):
        raise _http_error(410 if kw["subscription_info"]["endpoint"] == gone.endpoint else 500)
    out = push.send_many(db, items, webpush=answer)
    assert out == {"sent": 0, "dropped": 1, "failed": 1}
    left = db.query(PushSubscription).all()
    assert [s.endpoint for s in left] == [flaky.endpoint] and left[0].failures == 1
    for _ in range(push.MAX_FAILURES - 1):          # one that keeps failing goes too
        push.send_many(db, items, webpush=lambda **kw: (_ for _ in ()).throw(ConnectionError("down")))
    assert db.query(PushSubscription).count() == 0


def test_a_push_problem_never_breaks_the_notification(db, monkeypatch):
    ravi = make_employee(db, "Ravi")
    device(db, ravi)
    monkeypatch.setattr(push, "_engine", lambda: db.get_bind())          # as if this were the app's database
    tried = []

    def no_threads(*a, **k):
        tried.append(a)
        raise RuntimeError("no threads")
    monkeypatch.setattr(push._pool, "submit", no_threads)
    n = notify(db, ravi.id, "Leave approved", "ok", category="leave", event="leave_approved",
               params={"kind": "casual", "dates": "1 Dec"})
    assert n is not None and n.id and db.query(Notification).count() == 1 and len(tried) == 1
    monkeypatch.setattr(push, "push_key", lambda *a: (_ for _ in ()).throw(KeyError("bad")))
    assert notify(db, ravi.id, "Payslip ready", "ok", category="payroll", event="payslip_ready") is not None
    assert db.query(Notification).count() == 2
    # a sending error is counted, never raised
    items = [{"employee_id": ravi.id, "key": "payslip_ready", "title": "x", "body": "y", "url": "/payroll"}]
    assert push.send_many(db, items, webpush=lambda **kw: (_ for _ in ()).throw(ValueError("bad key")))["failed"] == 1


def test_unknown_events_and_rolled_back_ones_are_not_pushed(db, spawned):
    ravi = make_employee(db, "Ravi")
    device(db, ravi)
    notify(db, ravi.id, "Signed by everyone", "NDA (SR-1)", category="approval", event="sign_done")
    notify(db, ravi.id, "Holiday on Friday", category="announcement")
    notify(db, ravi.id, "Something new", category="general", event="not_a_push_event")
    notify(db, ravi.id, "Comp-off approved", category="leave", event="compoff_approved",
           params={"date": "1 Dec", "days": "1"})
    assert spawned == []
    notify(db, ravi.id, "Leave approved", "x", category="leave", event="leave_approved", commit=False)
    db.rollback()
    db.commit()
    assert spawned == []
    notify(db, ravi.id, "Leave approved", "x", category="leave", event="leave_approved", commit=False)
    notify(db, ravi.id, "Leave rejected", "y", category="leave", event="leave_rejected", commit=False)
    assert spawned == []                             # not before the commit
    db.commit()
    assert [i["title"] for i in spawned] == ["Leave approved", "Leave rejected"]
