"""Roadmap 42 C: employee-login QA fixes (EMP-17 "Other" documents, EMP-19/20 dependants, EMP-23 lower-is-better
key results, EMP-32 hidden posts' notifications).

    pytest tests/test_qa42_c.py -v
"""
from datetime import date

import pytest
from fastapi import HTTPException

import app.models.benefits  # noqa: F401
import app.models.feed  # noqa: F401
import app.models.okr  # noqa: F401
from app.models.notification import Notification
from app.services import benefits, feed, okr, vault
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PDF = b"%PDF-1.4 test"


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(vault, "_whatsapp", lambda db, emp, text: None)
    monkeypatch.setattr(feed, "FILES_DIR", str(tmp_path / "feed"))


# ─────────────────────────────────────────────────────────────── EMP-17

def test_other_documents_never_replace_each_other(db):
    make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    a = vault.add_mine(db, ravi, {"kind": "other", "notes": "Gas connection"}, "a.pdf", PDF)
    b = vault.add_mine(db, ravi, {"kind": "other", "notes": "Rent agreement"}, "b.pdf", PDF)
    db.refresh(a)
    assert not a.superseded and not b.superseded
    assert sorted(x["id"] for x in vault.mine(db, ravi)["documents"]) == sorted([a.id, b.id])
    p1 = vault.add_mine(db, ravi, {"kind": "degree", "number": "BE-2014-77"}, "p.pdf", PDF)
    p2 = vault.add_mine(db, ravi, {"kind": "degree", "number": "BE-2014-77"}, "p2.pdf", PDF)
    db.refresh(p1)
    assert p1.superseded and not p2.superseded                                # other kinds: as before


# ─────────────────────────────────────────────────────────────── EMP-19/20

def test_the_same_dependant_twice_or_a_second_parent_is_refused(db):
    ravi = make_employee(db, "Ravi")
    dad = benefits.save_dependant(db, ravi, {"name": "Ram Kumar", "relation": "father", "date_of_birth": date(1960, 1, 1)})
    with pytest.raises(HTTPException) as e:                                  # same person, other spacing and case
        benefits.save_dependant(db, ravi, {"name": " ram  KUMAR ", "relation": "father_in_law",
                                           "date_of_birth": date(1960, 1, 1)})
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:                                  # a second father
        benefits.save_dependant(db, ravi, {"name": "Shyam Kumar", "relation": "father", "date_of_birth": date(1961, 2, 2)})
    assert e.value.status_code == 409 and "father" in e.value.detail
    benefits.save_dependant(db, ravi, {"name": "Sita Devi", "relation": "mother", "date_of_birth": date(1962, 3, 3)})
    benefits.save_dependant(db, ravi, {"name": "Shyam Kumar", "relation": "father_in_law", "date_of_birth": date(1958, 4, 4)})
    with pytest.raises(HTTPException) as e:
        benefits.save_dependant(db, ravi, {"name": "Gita Devi", "relation": "mother", "date_of_birth": date(1963, 5, 5)})
    assert e.value.status_code == 409
    a = benefits.save_dependant(db, ravi, {"name": "Anu", "relation": "child", "date_of_birth": date(2015, 1, 1)})
    benefits.save_dependant(db, ravi, {"name": "Anu", "relation": "child", "date_of_birth": date(2018, 1, 1)})  # another DOB
    benefits.save_dependant(db, ravi, {"name": "Ram Kumar"}, dad)            # editing the same record is fine
    benefits.save_dependant(db, ravi, {"is_active": False}, dad)             # an inactive father makes room for another
    benefits.save_dependant(db, ravi, {"name": "New Father", "relation": "father", "date_of_birth": date(1959, 1, 1)})
    assert a.id


# ─────────────────────────────────────────────────────────────── EMP-23

@pytest.fixture
def objective(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi", manager=hr)
    o = okr.create_objective(db, ravi, {"title": "Zero customer escapes", "period": "Q4 2026"})
    return ravi, o


def test_a_lower_is_better_key_result_can_aim_for_zero(db, objective):
    ravi, o = objective
    with pytest.raises(HTTPException) as e:                                  # a normal one still needs a target above 0
        okr.add_key_result(db, ravi, o, {"title": "Customer escapes", "target_value": 0})
    assert e.value.detail[0]["loc"][-1] == "target_value"
    with pytest.raises(HTTPException) as e:                                  # lower is better needs where it starts
        okr.add_key_result(db, ravi, o, {"title": "Customer escapes", "target_value": 0, "lower_is_better": True})
    assert e.value.detail[0]["loc"][-1] == "start_value"
    with pytest.raises(HTTPException) as e:                                  # ... above the target
        okr.add_key_result(db, ravi, o, {"title": "Customer escapes", "target_value": 5, "lower_is_better": True,
                                         "start_value": 5})
    assert e.value.detail[0]["loc"][-1] == "start_value"
    g = okr.add_key_result(db, ravi, o, {"title": "Customer escapes", "target_value": 0, "lower_is_better": True,
                                         "start_value": 8})
    assert (g.current_value, g.progress_percentage, g.status) == (8, 0.0, "active")
    view = okr.kr_view(g)
    assert view["lower_is_better"] is True and view["start_value"] == 8
    okr.checkin(db, ravi, o, [{"goal_id": g.id, "current_value": 2}], "on_track", None)
    db.refresh(g)
    assert g.progress_percentage == 75.0 and g.status == "active"
    okr.checkin(db, ravi, o, [{"goal_id": g.id, "current_value": 0}], "on_track", None)
    db.refresh(g)
    assert g.progress_percentage == 100.0 and g.status == "achieved"
    okr.checkin(db, ravi, o, [{"goal_id": g.id, "current_value": 12}], "at_risk", None)   # worse than the start
    db.refresh(g)
    assert g.progress_percentage == 0.0


def test_editing_a_lower_is_better_key_result(db, objective):
    ravi, o = objective
    g = okr.add_key_result(db, ravi, o, {"title": "Rejects per 1000", "target_value": 2, "lower_is_better": True,
                                         "start_value": 10})
    okr.checkin(db, ravi, o, [{"goal_id": g.id, "current_value": 2}], "on_track", None)
    db.refresh(g)
    assert g.status == "achieved"
    okr.update_key_result(db, ravi, g.id, {"target_value": 1})               # a harder target: not reached yet
    db.refresh(g)
    assert g.status == "active" and g.progress_percentage == round(8 / 9 * 100, 1)
    with pytest.raises(HTTPException) as e:
        okr.update_key_result(db, ravi, g.id, {"start_value": 0.5})
    assert e.value.detail[0]["loc"][-1] == "start_value"
    normal = okr.add_key_result(db, ravi, o, {"title": "Audits done", "target_value": 4})
    assert normal.lower_is_better is False and normal.start_value is None


# ─────────────────────────────────────────────────────────────── EMP-32

def test_hiding_a_post_removes_staff_notifications_for_it(db):
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hr2", role="admin")
    ravi = make_employee(db, "Ravi")
    p = feed.announce(db, hr, {"text": "Canteen closed on Friday", "audience": None})["post"]
    link = f"/feed?post={p.id}"
    for who in (ravi, hr2):
        db.add(Notification(employee_id=who.id, title="New announcement", link=link))
    db.add(Notification(employee_id=ravi.id, title="Something else", link="/leaves"))
    db.commit()
    feed.set_post_hidden(db, hr, p.id, True, "Wrong date")
    left = db.query(Notification).filter(Notification.link == link).all()
    assert ravi.id not in [n.employee_id for n in left]                       # staff can't open it any more
    assert hr2.id in [n.employee_id for n in left]                            # HR still can
    assert db.query(Notification).filter(Notification.employee_id == ravi.id, Notification.link == "/leaves").count() == 1
    with pytest.raises(HTTPException) as e:
        feed.get_post(db, ravi, p.id)
    assert e.value.status_code == 404
