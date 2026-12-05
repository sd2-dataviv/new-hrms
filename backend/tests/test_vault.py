"""Phase 14 D: the document vault (upload, replace, HR's check, sharing, expiry reminders) and policy
acknowledgements (publish, audience, a new version asks again, reminders).

    pytest tests/test_vault.py -v
"""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from app.models.hr_policy import HRPolicy
from app.models.notification import Notification
from app.models.org import EmployeeIdDocument
from app.services import vault as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
JPG = b"\xff\xd8\xff\xe0" + b"2" * 120
PDF = b"%PDF-1.4 test"


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path))
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: None)          # never a real message


def lic(**kw):
    return {"kind": "driving_licence", "number": "MH12 2019 0001234", "expiry_date": str(date.today() + timedelta(days=400)),
            **kw}


def test_upload_checks_and_replace(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    with pytest.raises(HTTPException) as e:
        svc.add_mine(db, ravi, lic(expiry_date=""), "dl.jpg", JPG)
    assert e.value.detail[0]["loc"][-1] == "expiry_date"                    # a licence has an expiry
    with pytest.raises(HTTPException) as e:
        svc.add_mine(db, ravi, lic(kind="spaceship"), "dl.jpg", JPG)
    assert e.value.detail[0]["loc"][-1] == "kind"
    with pytest.raises(HTTPException) as e:
        svc.add_mine(db, ravi, lic(), "dl.txt", b"hello")
    assert e.value.status_code == 415
    d1 = svc.add_mine(db, ravi, lic(), "dl.jpg", JPG)
    assert (d1.status, d1.source, d1.superseded) == ("pending", "employee", False)
    assert db.query(Notification).filter(Notification.employee_id == hr.id).count() == 1
    d2 = svc.add_mine(db, ravi, lic(), "dl-new.jpg", JPG)                    # the same licence again: replaces
    db.refresh(d1)
    assert d1.superseded and not d2.superseded
    m = svc.mine(db, ravi)
    assert [x["id"] for x in m["documents"]] == [d2.id] and [x["id"] for x in m["history"]] == [d1.id]


def test_hr_checks_and_who_sees_it(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    boss = make_employee(db, "Boss", role="manager")
    d = svc.add_mine(db, ravi, lic(), "dl.jpg", JPG)
    with pytest.raises(HTTPException) as e:
        svc.reject(db, hr, d, "")
    assert e.value.detail[0]["loc"][-1] == "reason"
    svc.reject(db, hr, d, "The photo is blurred")
    assert d.status == "rejected" and d.reject_reason == "The photo is blurred"
    with pytest.raises(HTTPException):
        svc.verify(db, ravi, d)                                              # not HR
    svc.verify(db, hr, d)
    assert d.status == "verified" and d.reject_reason is None
    assert svc.can_see(ravi, d) and svc.can_see(hr, d) and not svc.can_see(boss, d)
    with pytest.raises(HTTPException):
        svc.share(db, hr, d, [ravi.id])                                      # only managers
    svc.share(db, hr, d, [boss.id])
    assert svc.can_see(boss, d)
    assert svc.doc_view(d, boss)["number"].endswith("1234") and svc.doc_view(d, boss)["number"].startswith("•")


def test_expiry_reminders_60_30_and_the_day_each_once(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    d = EmployeeIdDocument(employee_id=ravi.id, kind="visa", number="V1", expiry_date=date(2027, 3, 1))
    db.add(d)
    db.commit()
    assert svc.run_daily(db, date(2026, 12, 15))["sent"] == 0                # 76 days before
    assert svc.run_daily(db, date(2026, 12, 31))["sent"] == 1                # 60 days before
    assert svc.run_daily(db, date(2027, 1, 2))["sent"] == 0                  # once
    assert svc.run_daily(db, date(2027, 1, 30))["sent"] == 1                 # 30
    assert svc.run_daily(db, date(2027, 3, 1))["sent"] == 1                  # the day
    assert svc.run_daily(db, date(2027, 3, 2))["sent"] == 0
    old = EmployeeIdDocument(employee_id=ravi.id, kind="passport", number="P1", expiry_date=date(2027, 1, 10))
    db.add(old)
    db.commit()
    assert svc.run_daily(db, date(2027, 1, 12))["sent"] == 1                 # already expired: one message, not three
    assert svc.run_daily(db, date(2027, 1, 13))["sent"] == 0
    assert db.query(Notification).filter(Notification.employee_id == ravi.id).count() == 4


def test_a_policy_published_acknowledged_and_a_new_version_asks_again(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    asha = make_employee(db, "Asha")
    p = HRPolicy(policy_name="Mobile phones on the shop floor", category="conduct", description="No phones near machines.")
    db.add(p)
    db.commit()
    with pytest.raises(HTTPException):
        svc.acknowledge(db, ravi, p, "1.2.3.4", "test")                      # not published yet
    svc.publish(db, hr, p, True, None)
    assert p.version == 1 and [x.id for x in svc.pending_for(db, ravi)] == [p.id]
    svc.acknowledge(db, ravi, p, "1.2.3.4", "Chrome on Android")
    assert svc.pending_for(db, ravi) == [] and svc.status(db, p)["acknowledged"] == 1
    st = svc.status(db, p)
    assert st["audience"] == 3 and {x["id"] for x in st["pending"]} == {hr.id, asha.id}
    assert svc.remind(db, hr, p) == 1                                        # Asha (not HR themself)
    with pytest.raises(HTTPException):
        svc.remind(db, hr, p)                                                # once a day
    p.description = "No phones near machines or in the paint shop."
    svc.publish(db, hr, p, True, None)
    assert p.version == 2 and [x.id for x in svc.pending_for(db, ravi)] == [p.id]


def test_the_audience_by_department(db):
    from app.models.department import Department
    hr = make_employee(db, "Hr", role="admin")
    dep = Department(name="Paint shop")
    db.add(dep)
    db.commit()
    ravi = make_employee(db, "Ravi")
    asha = make_employee(db, "Asha")
    ravi.department_id = dep.id
    db.commit()
    p = HRPolicy(policy_name="Paint shop safety", category="conduct", description="Masks at all times.")
    db.add(p)
    db.commit()
    svc.publish(db, hr, p, True, {"departments": [dep.id]})
    assert [e.id for e in svc.audience(db, p)] == [ravi.id]
    assert svc.pending_for(db, asha) == []
    with pytest.raises(HTTPException):
        svc.acknowledge(db, asha, p, None, None)
