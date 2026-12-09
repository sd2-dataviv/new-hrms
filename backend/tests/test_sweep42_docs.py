"""Pre-tester sweep after 42: expired documents (own upload, renewal turned down, HR's list, HR adding one, WhatsApp)."""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from app.models.org import EmployeeIdDocument
from app.routers import org
from app.services import vault as svc
from app.services import wa_selfservice as wa
from test_vault import JPG, lic, setup  # noqa: F401  (fixture)
from test_wa_files import PHONE, inline, inbox, ravi, say  # noqa: F401  (fixture)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def field(e):
    return e.value.detail[0]["loc"][-1], e.value.detail[0]["msg"]


def test_an_expired_document_is_not_taken_from_the_person(db):
    make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    with pytest.raises(HTTPException) as e:
        svc.add_mine(db, ravi, lic(expiry_date=str(TODAY - timedelta(days=1))), "dl.jpg", JPG)
    assert field(e) == ("expiry_date", "This one has expired: add the renewed one")
    with pytest.raises(HTTPException) as e:
        svc.add_mine(db, ravi, lic(expiry_date="9999-12-31"), "dl.jpg", JPG)
    assert field(e)[0] == "expiry_date"
    with pytest.raises(HTTPException) as e:
        svc.add_mine(db, ravi, lic(issue_date="1900-01-01"), "dl.jpg", JPG)
    assert field(e)[0] == "issue_date"
    assert svc.add_mine(db, ravi, lic(expiry_date=str(TODAY)), "dl.jpg", JPG).status == "pending"   # still valid today


def test_a_renewal_turned_down_brings_the_old_one_back(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    old = svc.add_mine(db, ravi, lic(expiry_date=str(TODAY + timedelta(days=20))), "dl.jpg", JPG)
    svc.verify(db, hr, old)
    new = svc.add_mine(db, ravi, lic(expiry_date=str(TODAY + timedelta(days=3000))), "dl2.jpg", JPG)
    db.refresh(old)
    assert old.superseded
    svc.reject(db, hr, new, "The photo is blurred")
    db.refresh(old)
    assert not old.superseded                                                 # current again, with its reminders
    assert [x["id"] for x in svc.mine(db, ravi)["documents"]] == [old.id, new.id]
    svc.verify(db, hr, new)                                                   # HR changes their mind
    db.refresh(old)
    assert old.superseded


def test_hr_expiring_list_leaves_out_replaced_and_turned_down_documents(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    gone = EmployeeIdDocument(employee_id=ravi.id, kind="visa", number="V1", expiry_date=TODAY - timedelta(days=5),
                              superseded=True)
    bad = EmployeeIdDocument(employee_id=ravi.id, kind="passport", number="P1", expiry_date=TODAY + timedelta(days=9),
                             status="rejected")
    live = EmployeeIdDocument(employee_id=ravi.id, kind="work_permit", number="W1", expiry_date=TODAY + timedelta(days=9))
    db.add_all([gone, bad, live])
    db.commit()
    assert [r["id"] for r in org.expiring(days=90, db=db, _=hr)] == [live.id]
    assert org.expired_work_permits(db, [ravi.id], TODAY) == {}


def test_hr_adding_a_document_keeps_the_later_expiry_current(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    a = org.add_document(ravi.id, org.DocIn(kind="passport", number="P1", expiry_date=TODAY - timedelta(days=30)),
                         request=None, db=db, current_user=hr)
    b = org.add_document(ravi.id, org.DocIn(kind="passport", number="P1", expiry_date=TODAY + timedelta(days=3000)),
                         request=None, db=db, current_user=hr)
    c = org.add_document(ravi.id, org.DocIn(kind="passport", number="P1", expiry_date=TODAY - timedelta(days=4000)),
                         request=None, db=db, current_user=hr)              # an old one, as history
    live = [d.id for d in db.query(EmployeeIdDocument).filter_by(employee_id=ravi.id, superseded=False)]
    assert live == [b["id"]] and a["id"] != c["id"]
    assert org.expiring(days=90, db=db, _=hr) == []


def test_whatsapp_asks_again_for_an_expired_date_and_keeps_the_file(db, ravi):
    say(db, "my passport", media=inline())
    say(db, option="f:doc")
    say(db, option="dk:passport")
    say(db, "P 123 4567")
    past = TODAY - timedelta(days=10)
    out = say(db, past.strftime("%d-%m-%Y"))[0]["text"]
    assert "has expired" in out and "expiry date" in out
    assert len(inbox()) == 1 and db.query(EmployeeIdDocument).count() == 0
    later = TODAY + timedelta(days=900)
    assert "Saved" in say(db, later.strftime("%d-%m-%Y"))[0]["text"]
    assert db.query(EmployeeIdDocument).one().expiry_date == later and inbox() == []
    assert wa.parse_day(later.strftime("%d-%m-%Y")) == later


def test_preboarding_refuses_an_expired_visa(db):
    from app.services import preboarding
    from test_preboarding import errs
    from test_preboarding import setup as pre_setup
    hr, boss, c = pre_setup(db, "AE")
    ids = {"passport_no": "N1234567", "passport_expiry": str(TODAY + timedelta(days=900)), "visa_no": "V-1",
           "visa_expiry": str(TODAY - timedelta(days=2))}
    with pytest.raises(HTTPException) as e:
        preboarding.check_section(db, c, "ids", ids)
    assert "visa has expired" in errs(e)["visa_expiry"]
    assert preboarding.check_section(db, c, "ids", {**ids, "visa_expiry": ""})["visa_expiry"] is None
