"""§76 (§66 phase 10): Supplies: the opt-in module, requests (manager -> store), issue and back-orders, the
append-only ledger and its valuation, counts and adjustments with a limit, reorder suggestions, the forecast,
orders approved within the department budget, reports, roles and scope, the Inbox and the daily job.

    pytest tests/test_supplies_76.py -v
"""
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.core.dependencies import get_current_user
from app.models.candidate import Candidate
from app.models.department import Department
from app.models.location import Location
from app.models.manpower import HeadcountPlan, HeadcountPlanLine
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.supplies import (SupplyAdjustment, SupplyItem, SupplyLedger, SupplyOrder, SupplyOrderLine,
                                 SupplyRequest, SupplyRequestLine, SupplyStore)
from app.models.workflow import ApprovalDelegation
from app.routers import supplies as routes
from app.services import company_kind, org_scope
from app.services import supplies as supplies_jobs
from app.services import supplies_access as acc
from app.services import supplies_catalogue as cat
from app.services import supplies_forecast as fc
from app.services import supplies_orders as orders
from app.services import supplies_stock as stock
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def fresh_modules():
    company_kind.forget()
    yield
    company_kind.forget()


def person(db, name, site, role="employee", manager=None, dept=None):  # noqa: F811
    e = make_employee(db, name, role=role, manager=manager)
    e.location_id = site.id
    e.department_id = dept.id if dept else None
    db.commit()
    return e


def world(db):  # noqa: F811
    ent = LegalEntity(name="Acme India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules={"modules_on": ["supplies"]}, is_default=True)
    db.add(ent)
    db.flush()
    db.query(Location).filter_by(is_default=True).update({"entity_id": ent.id})
    a = Location(name="Pune", timezone="Asia/Kolkata", entity_id=ent.id, is_active=True)
    b = Location(name="Mumbai", timezone="Asia/Kolkata", entity_id=ent.id, is_active=True)
    adm, sales = Department(name="Administration"), Department(name="Sales")
    db.add_all([a, b, adm, sales])
    db.commit()
    hr = make_employee(db, "Hr", role="admin")
    w = SimpleNamespace(ent=ent, a=a, b=b, adm=adm, sales=sales, hr=hr)
    w.store_a = cat.save_store(db, hr, None, {"location_id": a.id, "name": "Pune Store", "department_id": adm.id,
                                              "is_default": True})["id"]
    w.store_b = cat.save_store(db, hr, None, {"location_id": b.id, "name": "Mumbai Store",
                                              "department_id": adm.id})["id"]
    w.sam, w.sid = person(db, "Sam", a), person(db, "Sid", b)
    w.bina, w.bobby = person(db, "Bina", a), person(db, "Bobby", a)
    w.mona = person(db, "Mona", a, role="manager")
    w.eva = person(db, "Eva", a, manager=w.mona, dept=sales)
    w.noman = person(db, "Noman", a, dept=sales)
    cat.grant(db, hr, {"employee_id": w.sam.id, "role": "storekeeper", "store_id": w.store_a})
    cat.grant(db, hr, {"employee_id": w.sid.id, "role": "storekeeper", "store_id": w.store_b})
    cat.grant(db, hr, {"employee_id": w.bina.id, "role": "buyer", "entity_id": ent.id})
    cat.grant(db, hr, {"employee_id": w.bobby.id, "role": "buyer", "entity_id": ent.id})
    w.sup = cat.save_supplier(db, w.bina, None, {"entity_id": ent.id, "name": "Paper Mart", "lead_time_days": 5})["id"]
    w.pens = cat.save_item(db, w.bina, None, {"entity_id": ent.id, "code": "pen", "name": "Blue Pen", "unit": "piece",
                                              "pack_size": 10, "price": 12, "supplier_id": w.sup})["id"]
    w.paper = cat.save_item(db, w.bina, None, {"entity_id": ent.id, "code": "A4", "name": "A4 Paper", "unit": "ream",
                                               "pack_size": 5, "price": 250, "supplier_id": w.sup})["id"]
    w.who = {"u": w.eva}
    api = _api(db, routes.router)
    api.dependency_overrides[get_current_user] = lambda: w.who["u"]
    w.c = TestClient(api)
    return w


def as_(w, user):
    w.who["u"] = user
    return w.c


def opening(db, w, store_id, item_id, qty, cost, at=None):  # noqa: F811
    rows = stock.post(db, w.sam, [{"store_id": store_id, "item_id": item_id, "kind": "opening", "qty": Decimal(str(qty)),
                                   "unit_cost": Decimal(str(cost)), "currency": "INR", "reason": "Opening stock"}])
    if at is not None:
        rows[0].at = at
    db.commit()


def on_hand(db, store_id, item_id):  # noqa: F811
    return stock.balances(db, store_id, [item_id]).get(item_id, (Decimal(0), Decimal(0)))


def ask(w, user, lines, store_id=None):
    r = as_(w, user).post("/api/supplies/requests", json={"store_id": store_id, "lines": lines})
    assert r.status_code == 201, r.text
    return r.json()


def approve(w, rid, by=None):
    r = as_(w, by or w.mona).post(f"/api/supplies/requests/{rid}/approve", json={})
    assert r.status_code == 200, r.text
    return r.json()


def issue(w, req, qtys, by=None):
    lines = [{"id": ln["id"], "qty": q} for ln, q in zip(req["lines"], qtys)]
    return as_(w, by or w.sam).post(f"/api/supplies/requests/{req['id']}/issue", json={"lines": lines})


def budget(db, w, amount, dept=None):  # noqa: F811
    month = acc.month_start(acc.local_today(w.ent)).strftime("%Y-%m")
    r = as_(w, w.bina).put("/api/supplies/budgets", json={"entity_id": w.ent.id, "department_id": (dept or w.adm).id,
                                                         "months": [month], "amount": amount})
    assert r.status_code == 200, r.text


def told(db, emp, start):  # noqa: F811
    return db.query(Notification).filter(Notification.employee_id == emp.id, Notification.title.like(f"{start}%")).count()


def open_lines(db, store_id, item_id):  # noqa: F811
    return (db.query(SupplyOrderLine).join(SupplyOrder, SupplyOrder.id == SupplyOrderLine.order_id)
            .filter(SupplyOrder.store_id == store_id, SupplyOrder.status == "suggested",
                    SupplyOrderLine.item_id == item_id).all())


# ─────────────────────────────────────────────── the opt-in module

def test_supplies_is_opt_in_and_refused_when_off(db):  # noqa: F811
    assert "supplies" in company_kind.off_of(LegalEntity(rules={})) and "supplies" in company_kind.off_of(
        LegalEntity(rules={"kind": "all"}))
    assert "supplies" not in company_kind.off_of(LegalEntity(rules={"modules_on": ["supplies"]}))
    assert company_kind.module_of("/api/supplies/requests") == "supplies"
    from app.services import company_profile
    assert "supplies" in company_profile.opt_in_on({"people": ["supplies"]})
    assert company_profile.clean({"people": ["supplies"]})["people"] == ["supplies"]     # the option is offered
    w = world(db)
    assert as_(w, w.eva).get("/api/supplies/catalogue").status_code == 200
    w.ent.rules = {"modules_on": []}
    db.commit()
    company_kind.forget()
    r = as_(w, w.eva).get("/api/supplies/catalogue")
    assert r.status_code == 403 and "switched off" in r.text
    assert acc.perms(db, w.sam) == set()                          # no desk while the company has it off


# ─────────────────────────────────────────────── S1 reorder and S2 issue

def test_below_the_reorder_point_makes_one_suggestion_and_tells_the_store_and_buyers(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.pens, 20, 12)
    stock.set_levels(db, w.sam, w.store_a, w.pens, {"reorder_point": 20})
    assert open_lines(db, w.store_a, w.pens) == []
    req = approve(w, ask(w, w.eva, [{"item_id": w.pens, "qty": 1}])["id"])
    assert issue(w, req, [1]).status_code == 200
    assert on_hand(db, w.store_a, w.pens)[0] == 19
    lines = open_lines(db, w.store_a, w.pens)
    assert len(lines) == 1 and lines[0].qty == 10                 # no history: back to the point, up to a pack of 10
    assert lines[0].why == "Below reorder point 20: position 19"
    o = db.get(SupplyOrder, lines[0].order_id)
    assert o.raised_by is None and o.supplier_id == w.sup and o.department_id == w.adm.id and o.total == Decimal("120")
    assert told(db, w.bina, "Suggested order") == 1 and told(db, w.sam, "Suggested order") == 1
    req2 = approve(w, ask(w, w.eva, [{"item_id": w.pens, "qty": 2}])["id"])
    assert issue(w, req2, [2]).status_code == 200
    assert len(open_lines(db, w.store_a, w.pens)) == 1            # still one line


def test_an_approved_request_is_issued_and_the_ledger_says_who_what_where_and_for_which_request(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.paper, 10, 250)
    sent = ask(w, w.eva, [{"item_id": w.paper, "qty": 2}])
    assert sent["status"] == "submitted" and sent["approver_id"] == w.mona.id
    r = issue(w, sent, [2])
    assert r.status_code == 409 and r.json()["code"] == "not_approved"
    req = approve(w, sent["id"])
    assert issue(w, req, [2], by=w.sid).status_code == 404       # another store's keeper
    assert issue(w, req, [3]).json()["code"] == "more_than_approved"
    done = issue(w, req, [2]).json()
    assert done["status"] == "issued"
    row = db.query(SupplyLedger).filter_by(kind="issue").one()
    assert (row.qty, row.store_id, row.item_id, row.request_id, row.request_line_id, row.issued_to_id,
            row.department_id, row.by_id) == (Decimal("-2"), w.store_a, w.paper, req["id"], req["lines"][0]["id"],
                                              w.eva.id, w.sales.id, w.sam.id)
    assert row.unit_cost == Decimal("250") and row.value == Decimal("-500")
    assert told(db, w.eva, "Supplies issued") == 1
    mine = as_(w, w.eva).get(f"/api/supplies/requests/{req['id']}").json()
    assert "on_hand" not in mine["lines"][0]
    cat_json = as_(w, w.eva).get("/api/supplies/catalogue").json()
    assert all(set(i) & {"price", "on_hand", "value", "avg_cost"} == set() for i in cat_json["items"])
    assert "on_hand" in as_(w, w.sam).get(f"/api/supplies/requests/{req['id']}").json()["lines"][0]


def test_no_manager_goes_straight_to_the_store(db):  # noqa: F811
    w = world(db)
    sent = ask(w, w.noman, [{"item_id": w.pens, "qty": 3}])
    assert sent["status"] == "approved" and sent["approver_id"] is None
    assert sent["decision_note"] == "No manager: sent to the store"
    assert told(db, w.sam, "Supplies to issue") == 1


# ─────────────────────────────────────────────── E2 back-orders

def test_out_of_stock_is_back_ordered_and_issued_when_it_arrives(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.paper, 3, 250)
    budget(db, w, 100000)
    req = approve(w, ask(w, w.eva, [{"item_id": w.paper, "qty": 5}])["id"])
    assert [i["available"] for i in as_(w, w.eva).get("/api/supplies/catalogue").json()["items"]
            if i["id"] == w.paper] == [False]
    part = issue(w, req, [3]).json()
    assert part["status"] == "partly_issued" and part["lines"][0]["status"] == "back_ordered"
    assert part["lines"][0]["left"] == 2
    assert told(db, w.eva, "Supplies issued in part") == 1
    r = issue(w, req, [1])
    assert r.status_code == 409 and r.json()["code"] == "not_enough_stock"
    made = as_(w, w.sam).post("/api/supplies/orders", json={"store_id": w.store_a, "supplier_id": w.sup,
                                                            "lines": [{"item_id": w.paper, "qty": 5}]}).json()
    assert made["status"] == "suggested" and made["source"] == "manual"
    assert as_(w, w.bina).post(f"/api/supplies/orders/{made['id']}/approve").status_code == 200
    got = as_(w, w.sam).post(f"/api/supplies/orders/{made['id']}/receive",
                             json={"lines": [{"id": made["lines_detail"][0]["id"], "qty": 5}], "delivery_note": "DN-7"})
    assert got.status_code == 200 and got.json()["status"] == "received"
    assert orders._ready_back_orders(db, w.store_a, {w.paper}) == 1   # the other keepers are told; Sam received it
    queue = as_(w, w.sam).get("/api/supplies/issue-queue").json()
    assert queue[0]["id"] == req["id"] and queue[0]["ready"]
    assert issue(w, queue[0], [2]).json()["status"] == "issued"


# ─────────────────────────────────────────────── N1 the ledger

def test_the_ledger_is_only_written_balances_are_sums_and_emptying_clears_the_value(db):  # noqa: F811
    for r in routes.router.routes:
        if "ledger" in r.path:
            assert r.methods <= {"GET", "HEAD"}, r.path
    w = world(db)
    opening(db, w, w.store_a, w.pens, 3, 10)
    stock.post(db, w.sam, [{"store_id": w.store_a, "item_id": w.pens, "kind": "receipt", "qty": Decimal(3),
                            "unit_cost": Decimal("11.111"), "currency": "INR"}])
    db.commit()
    qty, value = on_hand(db, w.store_a, w.pens)
    assert qty == 6 and value == Decimal("63.33")
    rows = db.query(SupplyLedger).filter_by(store_id=w.store_a, item_id=w.pens).all()
    assert sum(r.qty for r in rows) == qty and sum(r.value for r in rows) == value
    req = approve(w, ask(w, w.eva, [{"item_id": w.pens, "qty": 6}])["id"])
    issue(w, req, [6])
    assert on_hand(db, w.store_a, w.pens) == (Decimal(0), Decimal(0))        # no value left with no stock
    out = db.query(SupplyLedger).filter_by(kind="issue").one()
    assert out.value == Decimal("-63.33")


def test_returns_and_transfers_keep_their_cost(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.paper, 10, 250)
    req = issue(w, approve(w, ask(w, w.eva, [{"item_id": w.paper, "qty": 4}])["id"]), [4]).json()
    r = as_(w, w.sam).post(f"/api/supplies/request-lines/{req['lines'][0]['id']}/return",
                           json={"qty": 1, "reason": "Not needed"})
    assert r.status_code == 200 and r.json()["lines"][0]["qty_returned"] == 1
    back = db.query(SupplyLedger).filter_by(kind="return").one()
    assert back.unit_cost == Decimal("250") and back.value == Decimal("250")
    t = as_(w, w.sam).post("/api/supplies/transfers", json={"from_store_id": w.store_a, "to_store_id": w.store_b,
                                                            "lines": [{"item_id": w.paper, "qty": 2}]})
    assert t.status_code == 201
    out, inn = (db.query(SupplyLedger).filter_by(kind=k).one() for k in ("transfer_out", "transfer_in"))
    assert out.transfer_no == inn.transfer_no and out.value == -inn.value and inn.store_id == w.store_b
    assert on_hand(db, w.store_b, w.paper)[0] == 2 and told(db, w.sid, "Stock sent") == 1
    bad = as_(w, w.sam).post("/api/supplies/transfers", json={"from_store_id": w.store_a, "to_store_id": w.store_b,
                                                              "lines": [{"item_id": w.paper, "qty": 99}]})
    assert bad.status_code == 409 and bad.json()["code"] == "not_enough_stock"


# ─────────────────────────────────────────────── S3 counts and adjustments

def test_counts_need_a_reason_and_above_the_limit_wait_for_a_buyer(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.pens, 100, 12)
    opening(db, w, w.store_a, w.paper, 50, 250)
    c = as_(w, w.sam)
    r = c.post("/api/supplies/counts", json={"store_id": w.store_a, "lines": [{"item_id": w.pens, "counted": 95}]})
    assert r.status_code == 422 and "reason" in r.text
    r = c.post("/api/supplies/counts", json={"store_id": w.store_a, "lines": [
        {"item_id": w.pens, "counted": 95, "reason": "Miscount last month"},
        {"item_id": w.paper, "counted": 20, "reason": "Water damage"}]}).json()
    assert (r["posted"], r["waiting"]) == (1, 1)
    assert on_hand(db, w.store_a, w.pens)[0] == 95                # 5 x 12 = 60, within 5,000
    assert on_hand(db, w.store_a, w.paper)[0] == 50               # 30 x 250 = 7,500 waits
    waiting = db.query(SupplyAdjustment).filter_by(status="waiting").one()
    r = as_(w, w.sam).post(f"/api/supplies/adjustments/{waiting.id}/approve", json={})
    assert r.status_code == 403 and r.json()["code"] == "maker_cannot_approve"
    r = as_(w, w.bina).post(f"/api/supplies/adjustments/{waiting.id}/approve", json={})
    assert r.status_code == 200 and r.json()["status"] == "posted"
    assert on_hand(db, w.store_a, w.paper)[0] == 20
    row = db.query(SupplyLedger).filter_by(adjustment_id=waiting.id).one()
    assert row.qty == Decimal("-30") and row.by_id == w.bina.id
    assert told(db, w.sam, "Adjustment approved") == 1
    assert as_(w, w.bobby).post(f"/api/supplies/adjustments/{waiting.id}/approve", json={}).json()["code"] == "not_waiting"


def test_the_limit_counts_the_days_adjustments_together_and_a_rejection_posts_nothing(db):  # noqa: F811
    w = world(db)
    cat.save_settings(db, w.hr, w.ent.id, {"adjust_limit": 100})
    opening(db, w, w.store_a, w.pens, 100, 12)
    c = as_(w, w.sam)
    one = c.post("/api/supplies/adjustments", json={"store_id": w.store_a, "item_id": w.pens, "qty": -5,
                                                    "kind": "damaged", "reason": "Broken"}).json()
    two = c.post("/api/supplies/adjustments", json={"store_id": w.store_a, "item_id": w.pens, "qty": -5,
                                                    "kind": "damaged", "reason": "Broken again"}).json()
    assert (one["status"], two["status"]) == ("posted", "waiting")       # 60 + 60 > 100
    r = as_(w, w.bina).post(f"/api/supplies/adjustments/{two['id']}/reject", json={})
    assert r.status_code == 422
    r = as_(w, w.bina).post(f"/api/supplies/adjustments/{two['id']}/reject", json={"note": "Recount first"})
    assert r.json()["status"] == "rejected" and on_hand(db, w.store_a, w.pens)[0] == 95
    bad = as_(w, w.sam).post("/api/supplies/adjustments", json={"store_id": w.store_a, "item_id": w.pens, "qty": 5,
                                                                "kind": "damaged", "reason": "x"})
    assert bad.status_code == 422


def test_a_count_is_against_the_book_at_the_time_counted_and_the_sheet_is_blind(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.pens, 100, 12, at=datetime.utcnow() - timedelta(hours=3))
    issue(w, approve(w, ask(w, w.eva, [{"item_id": w.pens, "qty": 10}])["id"]), [10])
    counted_at = (datetime.utcnow() - timedelta(hours=2)).isoformat() + "Z"
    r = as_(w, w.sam).post("/api/supplies/counts", json={"store_id": w.store_a, "counted_at": counted_at,
                                                         "lines": [{"item_id": w.pens, "counted": 100}]}).json()
    assert r == {**r, "posted": 0, "waiting": 0, "unchanged": 1}  # 100 then: the later issue is not counted twice
    sheet = as_(w, w.sam).get(f"/api/supplies/count-sheet.xlsx?store_id={w.store_a}")
    ws = load_workbook(io.BytesIO(sheet.content)).active
    heads = [c.value for c in ws[3]]
    assert heads == ["Code", "Item", "Unit", "Counted"]
    stapler = cat.save_item(db, w.bina, None, {"entity_id": w.ent.id, "code": "STP", "name": "Stapler", "price": 150})
    found = as_(w, w.sam).post("/api/supplies/adjustments", json={"store_id": w.store_a, "item_id": stapler["id"],
                                                                  "qty": 1, "kind": "found", "reason": "In a drawer"})
    assert found.json()["unit_cost"] == 150                        # a find is never worth 0


def test_opening_stock_from_a_sheet_only_for_items_with_no_movements(db):  # noqa: F811
    w = world(db)
    wb = Workbook()
    ws = wb.active
    ws.append(["Code", "Quantity", "Unit Cost"])
    ws.append(["PEN", 40, 11])
    ws.append(["NOPE", 1, 1])
    buf = io.BytesIO()
    wb.save(buf)
    c = as_(w, w.sam)
    chk = c.post("/api/supplies/opening-stock/check", data={"store_id": w.store_a},
                 files={"file": ("o.xlsx", buf.getvalue())}).json()
    assert len(chk["rows"]) == 1 and chk["errors"][0]["code"] == "NOPE" and not chk["ok"]
    ws.delete_rows(3)
    buf = io.BytesIO()
    wb.save(buf)
    r = c.post("/api/supplies/opening-stock/apply", data={"store_id": w.store_a}, files={"file": ("o.xlsx", buf.getvalue())})
    assert r.status_code == 200 and on_hand(db, w.store_a, w.pens) == (Decimal(40), Decimal(440))
    again = c.post("/api/supplies/opening-stock/check", data={"store_id": w.store_a},
                   files={"file": ("o.xlsx", buf.getvalue())}).json()
    assert "already has movements" in again["errors"][0]["message"]


# ─────────────────────────────────────────────── S4 forecast and E1

def _history(db, w, store_id, item_id, per_month, start=date(2026, 6, 10), months=6, requester=None):  # noqa: F811
    req = SupplyRequest(requester_id=(requester or w.eva).id, store_id=store_id, status="issued",
                        submitted_at=datetime(2026, 1, 1))
    db.add(req)
    db.flush()
    ln = SupplyRequestLine(request_id=req.id, item_id=item_id, qty_requested=per_month * months,
                           qty_approved=per_month * months, qty_issued=per_month * months, status="done")
    db.add(ln)
    db.flush()
    for k in range(months):
        d = acc.add_months(start, k).replace(day=10)
        db.add(SupplyLedger(store_id=store_id, item_id=item_id, kind="issue", qty=-per_month, unit_cost=1,
                            value=-per_month, currency="INR", request_id=req.id, request_line_id=ln.id,
                            by_id=w.sam.id, at=datetime.combine(d, datetime.min.time()) + timedelta(hours=6)))
    db.commit()


def _site_c(db, w, heads=10):  # noqa: F811
    c = Location(name="Chennai", timezone="Asia/Kolkata", entity_id=w.ent.id, is_active=True)
    db.add(c)
    db.commit()
    for k in range(heads):
        e = make_employee(db, f"Worker{k}")
        e.location_id, e.join_date = c.id, datetime(2025, 1, 1)
    db.commit()
    store = cat.save_store(db, w.hr, None, {"location_id": c.id, "name": "Chennai Store", "department_id": w.adm.id})
    return c, db.get(SupplyStore, store["id"])


def _plan(db, w, site, this_month, next_month, status="approved"):  # noqa: F811
    heads = [10] * 12
    heads[8], heads[9] = this_month, next_month                   # FY from April 2026: Dec = 8, Jan = 9
    p = HeadcountPlan(entity_id=w.ent.id, fy_start=2026, start_month=4, granularity="month", status=status, version=1)
    p.lines.append(HeadcountPlanLine(location_id=site.id, headcount=heads))
    db.add(p)
    db.commit()
    return p


def test_the_forecast_uses_six_months_of_issues_the_headcount_plan_and_rounds_to_the_pack(db):  # noqa: F811
    w = world(db)
    site, store = _site_c(db, w)
    item = cat.save_item(db, w.bina, None, {"entity_id": w.ent.id, "code": "TONER", "name": "Toner", "pack_size": 12,
                                            "price": 900, "lead_time_days": 15})["id"]
    first = stock.post(db, w.sam, [{"store_id": store.id, "item_id": item, "kind": "opening", "qty": Decimal(150),
                                    "unit_cost": Decimal(900), "currency": "INR"}], check=False)
    first[0].at = datetime(2026, 5, 20)
    db.commit()
    _history(db, w, store.id, item, 20)
    plan = _plan(db, w, site, 10, 11)
    row = fc.store_forecast(db, store, [item], today=date(2026, 12, 15))[item]
    assert row["history_months"] == 6 and row["avg_use"] == 20 and row["factor"] == 1.1
    assert row["forecast"] == 22 and row["safety_stock"] == 11 and row["on_hand"] == 30
    assert row["suggested"] == 12                                   # 22 - 30 + 11 = 3, up to a pack of 12
    assert "x people 1.1" in row["basis"]
    plan.status = "draft"                                           # no plan: joiners and leavers
    db.add(Candidate(name="New Joiner", phone="9000000001", location_id=site.id, designation="Clerk",
                     joining_date=date(2027, 1, 10), status="accepted"))
    db.commit()
    assert fc.store_forecast(db, store, [item], today=date(2026, 12, 15))[item]["factor"] == 1.1
    plan.status = "approved"
    plan.lines[0].headcount = [10] * 8 + [10, 100, 10, 10]
    db.commit()
    assert fc.store_forecast(db, store, [item], today=date(2026, 12, 15))[item]["factor"] == 2   # kept to 2


def test_no_history_falls_back_to_the_reorder_point_and_part_history_counts_full_months_only(db):  # noqa: F811
    w = world(db)
    site, store = _site_c(db, w)
    glue = cat.save_item(db, w.bina, None, {"entity_id": w.ent.id, "code": "GLUE", "name": "Glue"})["id"]
    tape = cat.save_item(db, w.bina, None, {"entity_id": w.ent.id, "code": "TAPE", "name": "Tape"})["id"]
    stock.set_levels(db, w.hr, store.id, glue, {"reorder_point": 7})
    rows = fc.store_forecast(db, store, [glue, tape], today=date(2026, 12, 15))
    assert rows[glue]["no_history"] and rows[glue]["forecast"] == 7 and rows[tape]["forecast"] == 0
    first = stock.post(db, w.sam, [{"store_id": store.id, "item_id": tape, "kind": "opening", "qty": Decimal(50),
                                    "unit_cost": Decimal(1), "currency": "INR"}], check=False)
    first[0].at = datetime(2026, 9, 10)
    db.commit()
    _history(db, w, store.id, tape, 6, start=date(2026, 9, 10), months=3)
    row = fc.store_forecast(db, store, [tape], today=date(2026, 12, 15))[tape]
    assert row["history_months"] == 2 and row["avg_use"] == 6       # October and November


def test_suggest_from_the_forecast_adds_lines_for_storekeepers_and_buyers_only(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.pens, 1, 12)
    stock.set_levels(db, w.bina, w.store_a, w.paper, {"reorder_point": 3})
    assert as_(w, w.eva).post("/api/supplies/forecast/suggest", json={"store_id": w.store_a}).status_code == 404
    r = as_(w, w.sam).post("/api/supplies/forecast/suggest", json={"store_id": w.store_a, "item_ids": [w.paper]})
    assert r.status_code == 200
    assert len(open_lines(db, w.store_a, w.paper)) == 1
    view = as_(w, w.bina).get(f"/api/supplies/forecast?store_id={w.store_a}").json()
    assert {x["code"] for x in view["rows"]} >= {"PEN", "A4"} and "people" in view
    assert as_(w, w.bina).get(f"/api/supplies/forecast.xlsx?store_id={w.store_a}").status_code == 200


# ─────────────────────────────────────────────── S5 orders and budgets

def test_nothing_is_ordered_before_a_buyer_approves_within_the_department_budget(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.pens, 20, 12)
    stock.set_levels(db, w.sam, w.store_a, w.pens, {"reorder_point": 20})
    issue(w, approve(w, ask(w, w.eva, [{"item_id": w.pens, "qty": 1}])["id"]), [1])
    oid = open_lines(db, w.store_a, w.pens)[0].order_id
    month = acc.month_start(acc.local_today(w.ent))
    assert orders.committed(db, w.ent.id, w.adm.id, month) == 0
    r = as_(w, w.bina).post(f"/api/supplies/orders/{oid}/approve")
    assert r.status_code == 409 and r.json()["code"] == "no_budget"
    budget(db, w, 50)
    r = as_(w, w.bina).post(f"/api/supplies/orders/{oid}/approve")
    assert r.json()["code"] == "over_budget" and "short by INR 70.00" in r.json()["detail"]
    r = as_(w, w.sam).post(f"/api/supplies/orders/{oid}/approve")
    assert r.status_code == 403 and r.json()["code"] == "maker_cannot_approve"
    budget(db, w, 1000)
    ok = as_(w, w.bina).post(f"/api/supplies/orders/{oid}/approve").json()
    assert ok["status"] == "approved" and ok["number"] == f"PO-{month.year}-0001"
    assert ok["budget_amount"] == 1000 and ok["committed_before"] == 0
    assert orders.committed(db, w.ent.id, w.adm.id, month) == 120
    assert as_(w, w.bobby).post(f"/api/supplies/orders/{oid}/approve").json()["code"] == "order_not_open"
    pdf = as_(w, w.bina).get(f"/api/supplies/orders/{oid}.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    line = ok["lines_detail"][0]["id"]
    r = as_(w, w.sam).post(f"/api/supplies/orders/{oid}/receive", json={"lines": [{"id": line, "qty": 11}]})
    assert r.json()["code"] == "more_than_ordered"
    r = as_(w, w.sam).post(f"/api/supplies/orders/{oid}/receive", json={"lines": [{"id": line, "qty": 4}]}).json()
    assert r["status"] == "part_received" and on_hand(db, w.store_a, w.pens)[0] == 23
    assert db.query(SupplyLedger).filter_by(kind="receipt").one().unit_cost == Decimal("12")
    assert as_(w, w.bina).post(f"/api/supplies/orders/{oid}/close", json={}).status_code == 422
    closed = as_(w, w.bina).post(f"/api/supplies/orders/{oid}/close", json={"note": "Supplier ran out"}).json()
    assert closed["status"] == "closed" and orders.committed(db, w.ent.id, w.adm.id, month) == 48


def test_a_storekeepers_order_is_approved_by_a_buyer_and_cancelling_releases_the_budget(db):  # noqa: F811
    w = world(db)
    budget(db, w, 1000)
    month = acc.month_start(acc.local_today(w.ent))
    made = as_(w, w.sam).post("/api/supplies/orders", json={"store_id": w.store_a, "lines": [
        {"item_id": w.pens, "qty": 10}]}).json()
    assert made["raised_by"] == w.sam.id and made["total"] == 120 and made["supplier_id"] is None
    r = as_(w, w.bina).post(f"/api/supplies/orders/{made['id']}/approve")
    assert r.json()["code"] == "supplier_needed"
    r = as_(w, w.bina).put(f"/api/supplies/orders/{made['id']}", json={"supplier_id": w.sup})
    assert r.status_code == 200
    assert as_(w, w.bina).post(f"/api/supplies/orders/{made['id']}/approve").json()["status"] == "approved"
    assert told(db, w.sam, "Order PO-") == 1
    assert orders.committed(db, w.ent.id, w.adm.id, month) == 120
    r = as_(w, w.bina).post(f"/api/supplies/orders/{made['id']}/cancel", json={"note": "Not needed now"})
    assert r.json()["status"] == "cancelled" and orders.committed(db, w.ent.id, w.adm.id, month) == 0
    assert as_(w, w.sam).put(f"/api/supplies/orders/{made['id']}", json={"note": "x"}).json()["code"] == "order_not_open"


def test_lines_move_to_another_suppliers_order_and_a_rejected_suggestion_waits_seven_days(db):  # noqa: F811
    w = world(db)
    other = cat.save_supplier(db, w.bina, None, {"entity_id": w.ent.id, "name": "Office Hub"})["id"]
    opening(db, w, w.store_a, w.pens, 5, 12)
    opening(db, w, w.store_a, w.paper, 5, 250)
    stock.set_levels(db, w.sam, w.store_a, w.pens, {"reorder_point": 10})
    stock.set_levels(db, w.sam, w.store_a, w.paper, {"reorder_point": 10})
    o = db.get(SupplyOrder, open_lines(db, w.store_a, w.pens)[0].order_id)
    assert len(o.lines) == 2
    paper_line = next(ln.id for ln in o.lines if ln.item_id == w.paper)
    moved = as_(w, w.bina).post(f"/api/supplies/orders/{o.id}/move-lines",
                                json={"line_ids": [paper_line], "supplier_id": other}).json()
    assert moved["supplier_id"] == other and len(moved["lines_detail"]) == 1
    r = as_(w, w.bina).post(f"/api/supplies/orders/{o.id}/reject", json={"note": "Use the old stock"})
    assert r.json()["status"] == "rejected"
    supplies_jobs.run_daily(db)
    assert open_lines(db, w.store_a, w.pens) == []                 # held back after the rejection


# ─────────────────────────────────────────────── S6 reports

def test_the_reports_and_their_excel(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_a, w.paper, 2, 250)
    opening(db, w, w.store_a, w.pens, 500, 12)
    stock.set_levels(db, w.sam, w.store_a, w.pens, {"max_level": 100})
    issue(w, approve(w, ask(w, w.eva, [{"item_id": w.paper, "qty": 2}])["id"]), [2])
    budget(db, w, 5000, dept=w.sales)
    c = as_(w, w.bina)
    outs = c.get("/api/supplies/reports/stockouts").json()["rows"]
    assert [(x["code"], x["times_out"], x["out_now"]) for x in outs] == [("A4", 1, True)]
    over = c.get("/api/supplies/reports/overstock").json()["rows"]
    assert over[0]["code"] == "PEN" and over[0]["excess"] == 400 and over[0]["excess_value"] == 4800
    ful = c.get("/api/supplies/reports/fulfilment").json()
    assert ful["rows"][0]["requests"] == 1 and ful["rows"][0]["median_hours"] >= 0
    spend = c.get("/api/supplies/reports/spend").json()["rows"]
    sales = [x for x in spend if x["department"] == "Sales"][0]
    assert sales["issued"] == 500 and sales["budget"] == 5000
    vals = {x["store"]: x["value"] for x in c.get("/api/supplies/reports/valuation").json()["rows"]}
    assert vals == {"Mumbai Store": 0, "Pune Store": 6000}
    for kind in ("stockouts", "overstock", "fulfilment", "spend", "valuation"):
        x = c.get(f"/api/supplies/reports/{kind}.xlsx")
        assert x.status_code == 200 and load_workbook(io.BytesIO(x.content)).active.max_row >= 1
    assert as_(w, w.eva).get("/api/supplies/reports/valuation").json()["rows"] == []


# ─────────────────────────────────────────────── roles, scope, HR

def test_who_decides_requests(db):  # noqa: F811
    w = world(db)
    boss = person(db, "Boss", w.a, role="manager")
    w.mona.reporting_manager_id = boss.id
    max_ = person(db, "Max", w.a, role="manager")
    raj = person(db, "Raj", w.a, manager=max_)
    db.add(ApprovalDelegation(delegator_id=boss.id, delegate_id=w.mona.id, start_date=date.today() - timedelta(days=1),
                              end_date=date.today() + timedelta(days=5)))
    db.commit()
    own = ask(w, w.mona, [{"item_id": w.pens, "qty": 1}])
    assert own["approver_id"] == boss.id
    r = as_(w, w.mona).post(f"/api/supplies/requests/{own['id']}/approve", json={})
    assert r.status_code == 403 and r.json()["code"] == "own_request"
    other = ask(w, raj, [{"item_id": w.pens, "qty": 1}])
    r = as_(w, w.mona).post(f"/api/supplies/requests/{other['id']}/approve", json={})
    assert r.status_code == 403 and r.json()["code"] == "not_your_team"
    eva = ask(w, w.eva, [{"item_id": w.pens, "qty": 4}])
    cut = as_(w, w.mona).post(f"/api/supplies/requests/{eva['id']}/approve",
                              json={"lines": [{"id": eva["lines"][0]["id"], "qty": 2}]}).json()
    assert cut["lines"][0]["qty_approved"] == 2
    assert as_(w, w.mona).post(f"/api/supplies/requests/{eva['id']}/approve", json={}).json()["code"] == "not_waiting"
    later = ask(w, w.eva, [{"item_id": w.pens, "qty": 1}])
    assert as_(w, w.mona).post(f"/api/supplies/requests/{later['id']}/reject", json={}).status_code == 422
    assert as_(w, w.eva).post(f"/api/supplies/requests/{later['id']}/cancel").json()["status"] == "cancelled"
    assert [x["id"] for x in as_(w, w.mona).get("/api/supplies/team-requests?status=submitted").json()] == []


def test_roles_are_given_by_hr_never_both_in_one_company_and_never_to_oneself(db):  # noqa: F811
    w = world(db)
    with pytest.raises(Exception) as e:
        cat.grant(db, w.hr, {"employee_id": w.bina.id, "role": "storekeeper", "store_id": w.store_a})
    assert getattr(e.value, "code", None) == "role_conflict"
    with pytest.raises(Exception) as e:
        cat.grant(db, w.hr, {"employee_id": w.sam.id, "role": "buyer", "entity_id": w.ent.id})
    assert getattr(e.value, "code", None) == "role_conflict"
    with pytest.raises(Exception) as e:
        cat.grant(db, w.hr, {"employee_id": w.hr.id, "role": "storekeeper", "store_id": w.store_b})
    assert getattr(e.value, "status_code", None) == 403
    assert acc.perms(db, w.sam) == {"supplies.desk"} and acc.perms(db, w.eva) == set()
    assert acc.perms(db, w.hr) == {"supplies.desk"}
    assert as_(w, w.eva).get(f"/api/supplies/stock?store_id={w.store_a}").status_code == 404
    assert as_(w, w.hr).get(f"/api/supplies/stock?store_id={w.store_a}").status_code == 200
    assert db.get(SupplyStore, w.store_a).is_default and not db.get(SupplyStore, w.store_b).is_default
    other = cat.save_store(db, w.hr, None, {"location_id": w.a.id, "name": "Pune Annexe", "is_default": True})
    assert other["is_default"] and not db.get(SupplyStore, w.store_a).is_default        # one default per site
    cat.save_store(db, w.hr, w.store_a, {"is_default": True})
    me = as_(w, w.sam).get("/api/supplies/me").json()
    assert me["storekeeper_of"] == [w.store_a] and me["buyer_of"] == [] and me["default_store_id"] == w.store_a


def test_another_companys_rows_stay_out_and_scoped_hr_sees_its_own(db):  # noqa: F811
    w = world(db)
    uae = LegalEntity(name="Acme UAE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={}, rules={"modules_on": ["supplies"]})
    db.add(uae)
    db.flush()
    dxb = Location(name="Dubai", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dxb)
    db.commit()
    s_uae = cat.save_store(db, w.hr, None, {"location_id": dxb.id, "name": "Dubai Store"})["id"]
    uae_order = SupplyOrder(entity_id=uae.id, store_id=s_uae, status="suggested", currency="AED", raised_at=datetime.utcnow())
    db.add(uae_order)
    db.commit()
    assert as_(w, w.bina).get(f"/api/supplies/orders/{uae_order.id}").status_code == 404
    assert as_(w, w.bina).get(f"/api/supplies/stock?store_id={s_uae}").status_code == 404
    item = cat.save_item(db, w.hr, None, {"entity_id": uae.id, "code": "PEN", "name": "Pen"})
    assert item["entity_id"] == uae.id                              # codes are per company
    t = as_(w, w.sam).post("/api/supplies/transfers", json={"from_store_id": w.store_a, "to_store_id": s_uae,
                                                            "lines": [{"item_id": w.pens, "qty": 1}]})
    assert t.status_code == 422
    uae_hr = make_employee(db, "UaeHr", role="admin")
    db.add(HRScope(employee_id=uae_hr.id, entity_id=uae.id))
    db.commit()
    org_scope.apply(db, uae_hr)
    view = cat.setup_view(db, uae_hr)
    assert [s["name"] for s in view["stores"]] == ["Dubai Store"]
    assert [i.code for i in db.query(SupplyItem)] == ["PEN"] and db.query(SupplyItem).one().entity_id == uae.id


def test_an_item_or_store_in_use_is_not_switched_off(db):  # noqa: F811
    w = world(db)
    opening(db, w, w.store_b, w.pens, 5, 12)
    ask(w, w.eva, [{"item_id": w.paper, "qty": 1}])
    r = as_(w, w.bina).put(f"/api/supplies/items/{w.paper}", json={"is_active": False})
    assert r.status_code == 409 and r.json()["code"] == "item_in_use"
    with pytest.raises(Exception) as e:
        cat.save_store(db, w.hr, w.store_b, {"is_active": False})
    assert getattr(e.value, "code", None) == "store_in_use"
    with pytest.raises(Exception) as e:                          # its stock history stays at its site
        cat.save_store(db, w.hr, w.store_b, {"location_id": w.a.id})
    assert getattr(e.value, "code", None) == "store_in_use"


# ─────────────────────────────────────────────── Inbox and the daily job

def test_the_inbox_and_the_daily_reminders(db):  # noqa: F811
    w = world(db)
    sent = ask(w, w.eva, [{"item_id": w.pens, "qty": 1}])
    items = supplies_jobs.inbox_items(db, w.mona)
    assert [i["kind"] for i in items] == ["supplies_request"]
    reject = next(a for a in items[0]["actions"] if a["action"] == "reject")
    assert reject["note_required"] and reject["path"] == f"/api/supplies/requests/{sent['id']}/reject"
    from app.services import inbox
    assert any(i["kind"] == "supplies_request" for i in inbox.items_for(db, w.mona))
    req = db.get(SupplyRequest, sent["id"])
    req.submitted_at = datetime.utcnow() - timedelta(days=3)
    db.commit()
    assert supplies_jobs.run_daily(db)["reminders"] == 1
    assert supplies_jobs.run_daily(db)["reminders"] == 0
    assert told(db, w.mona, "Reminder: supplies request") == 1
    approve(w, sent["id"])
    assert [i["kind"] for i in supplies_jobs.inbox_items(db, w.sam)] == ["supplies_issue"]
    opening(db, w, w.store_a, w.paper, 1, 250)
    stock.set_levels(db, w.sam, w.store_a, w.paper, {"reorder_point": 5})
    assert {i["kind"] for i in supplies_jobs.inbox_items(db, w.bina)} == {"supplies_order"}
