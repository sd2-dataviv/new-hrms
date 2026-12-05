"""Phase 14 C: assets — book value, the movement rules, acknowledgement, owners per category, exit charges,
alerts, labels, and the bulk import.

    pytest tests/test_assets.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.models.asset import Asset, AssetCategory
from app.models.notification import Notification
from app.services import assets as svc
from app.services import bulk_import
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: None)          # never a real message


def cat(db, name):
    svc.ensure_defaults(db)
    return db.query(AssetCategory).filter(AssetCategory.name == name).one()


def laptop(db, hr, **kw):
    return svc.create(db, hr, {"category_id": cat(db, "Laptop").id, "name": "Dell Latitude 5440",
                               "serial": kw.pop("serial", "SN1"), "cost": 72_000, "purchase_date": "2025-06-15", **kw})


def test_book_value_straight_line(db):
    hr = make_employee(db, "Hr", role="admin")
    a = laptop(db, hr)
    assert a.tag == "LAP-0001" and a.status == "in_stock" and a.condition == "new"
    assert svc.book_value(a, date(2025, 6, 15)) == 72_000
    assert svc.book_value(a, date(2026, 6, 15)) == 48_000                     # 12 of 36 months gone
    assert svc.book_value(a, date(2026, 6, 14)) == 50_000                     # 11 months
    assert svc.book_value(a, date(2029, 1, 1)) == 0
    sim = svc.create(db, hr, {"category_id": cat(db, "SIM card").id, "name": "Jio SIM", "cost": 200})
    assert svc.book_value(sim) == 200 and sim.tag == "SIM-0001"                  # life 0: not depreciated
    with pytest.raises(HTTPException) as e:
        laptop(db, hr)                                                           # the same serial
    assert e.value.detail[0]["loc"][-1] == "serial"
    with pytest.raises(HTTPException) as e:
        laptop(db, hr, serial="SN9", purchase_date="2099-01-01")
    assert e.value.detail[0]["loc"][-1] == "purchase_date"


def test_hand_over_acknowledge_return_damaged_to_repair(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    a = laptop(db, hr)
    svc.assign(db, hr, a, ravi.id)
    assert a.status == "assigned" and a.holder_id == ravi.id and a.acknowledged_at is None
    assert db.query(Notification).filter(Notification.employee_id == ravi.id).count() == 1
    with pytest.raises(HTTPException):
        svc.assign(db, hr, a, hr.id)                                              # not in stock
    with pytest.raises(HTTPException):
        svc.acknowledge(db, hr, a)                                                # not theirs
    svc.acknowledge(db, ravi, a)
    assert a.acknowledged_at is not None
    with pytest.raises(HTTPException) as e:
        svc.return_(db, hr, a, "damaged", "repair", "")
    assert e.value.detail[0]["loc"][-1] == "note"
    svc.return_(db, hr, a, "damaged", "repair", "Cracked screen")
    assert (a.status, a.holder_id, a.condition) == ("in_repair", None, "damaged")
    svc.repair_back(db, hr, a, 4500, "good", "Screen replaced")
    assert a.status == "in_stock" and a.condition == "good"
    kinds = [m.kind for m in a.movements]
    assert kinds == ["added", "assigned", "acknowledged", "returned", "repair_out", "repair_back"]
    with pytest.raises(HTTPException):
        svc.retire(db, hr, a, "")
    svc.retire(db, hr, a, "Sold to the staff")
    assert a.status == "retired"


def test_category_owners_manage_only_their_category(db):
    hr = make_employee(db, "Hr", role="admin")
    it = make_employee(db, "Itguy")
    c = cat(db, "Laptop")
    c.owners = [it.id]
    db.commit()
    a = svc.create(db, it, {"category_id": c.id, "name": "HP ProBook"})
    assert svc.managed_ids(db, it) == [c.id]
    with pytest.raises(HTTPException) as e:
        svc.create(db, it, {"category_id": cat(db, "Vehicle").id, "name": "Tata Ace"})
    assert e.value.status_code == 403
    assert a.created_by == it.id


def test_the_holder_reports_it_lost_and_the_exit_charge(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    a = laptop(db, hr)
    phone = svc.create(db, hr, {"category_id": cat(db, "Phone").id, "name": "Redmi 13", "cost": 12_000,
                                "purchase_date": str(date.today())})
    svc.assign(db, hr, a, ravi.id)
    svc.assign(db, hr, phone, ravi.id)
    with pytest.raises(HTTPException):
        svc.report_lost(db, ravi, phone, "")
    svc.report_lost(db, ravi, phone, "Left on the bus on 10 Nov")
    assert phone.status == "lost"
    items = {i["code"]: i["amount"] for i in svc.settlement_items(db, ravi.id)}
    assert items == {f"asset:{a.id}": -svc.book_value(a), f"asset:{phone.id}": -12_000}
    with pytest.raises(HTTPException) as e:
        svc.set_exit_charge(db, hr, a, 1000, "")                                  # below the book value: a reason
    assert e.value.detail[0]["loc"][-1] == "note"
    svc.set_exit_charge(db, hr, a, 0, "Old laptop, waived")
    items = svc.settlement_items(db, ravi.id)
    assert [i["code"] for i in items] == [f"asset:{phone.id}"]                    # 0: waived, no line
    svc.settle_with_fnf(db, items)
    db.commit()
    assert phone.status == "lost" and phone.movements[-1].kind == "charge"


def test_alerts_once_each(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    a = laptop(db, hr, warranty_end=str(date.today() + timedelta(days=10)))
    svc.assign(db, hr, a, ravi.id)
    a.assigned_at = datetime.utcnow() - timedelta(days=5)
    ravi.is_active = False
    db.commit()
    out = svc.run_daily(db)
    assert out["sent"] == 4                     # warranty, a leaver holds it, the person's reminder, the managers'
    assert svc.run_daily(db)["sent"] == 0
    al = svc.alerts(db, hr)
    assert [x["id"] for x in al["warranty"]] == [a.id] and [x["id"] for x in al["leavers"]] == [a.id]


def test_labels_pdf_has_qr_codes(db):
    hr = make_employee(db, "Hr", role="admin")
    a = laptop(db, hr)
    pdf = svc.labels_pdf([a], "Acme", "https://hr.example.test")
    assert pdf.startswith(b"%PDF") and b"/Image" in pdf


def test_bulk_import_of_assets(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.employee_code = "E1023"
    db.commit()
    svc.ensure_defaults(db)
    rows = [(4, {"category": "Laptop", "name": "Lenovo T14", "serial": "LX1", "cost": "65,000", "holder_code": "e1023"}),
            (5, {"category": "Spaceship", "name": "X"}),
            (6, {"category": "Phone", "name": "Moto G", "tag": "PHN-0100", "purchase_date": "2025-13-01"}),
            (7, {"category": "Laptop", "name": "Lenovo T14", "serial": "LX1"})]
    plan = bulk_import.check(db, "assets", rows)
    bad = {(e["row"], e["column"]) for e in plan.errors}
    assert (5, "category") in bad and (6, "purchase_date") in bad and (7, "serial") in bad
    out = bulk_import.apply(db, plan, hr.id)
    db.commit()
    assert out["created"] == 1
    a = db.query(Asset).filter(Asset.serial == "LX1").one()
    assert a.status == "assigned" and a.holder_id == ravi.id and a.acknowledged_at is not None and a.cost == 65_000
