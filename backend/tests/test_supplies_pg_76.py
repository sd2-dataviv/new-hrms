"""§76 on a real PostgreSQL 16 (skipped without PG_TEST_URL): no model differences, the stock ledger is append-only
(trigger and runtime login), a delete stops at the foreign key, two sessions never issue the last unit twice,
approve one order twice or overspend one budget, and the migration goes down and up again.

    PG_TEST_URL=postgresql://hr_user:<pw>@127.0.0.1:55476/hr_manager pytest tests/test_supplies_pg_76.py -v

The database must be a throwaway one (its schema is dropped and rebuilt). hr_user must be its superuser.
"""
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

PG = os.environ.get("PG_TEST_URL", "")
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
BACKEND = Path(__file__).resolve().parent.parent
RUNTIME_PW = "runtime-test-password-123"
DOWN = "85226480d5d7"                  # the migration before §76's (§75's, since the merge into main)


def _alembic(*args):
    env = {**os.environ, "DATABASE_URL": PG}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]


def _engine(url=PG, **kw):
    return create_engine(url, poolclass=NullPool, **kw)


def _one(sql, **p):
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        return c.execute(text(sql), p).scalar()


@pytest.fixture(scope="module")
def migrated():
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN "
                       "EXECUTE 'DROP OWNED BY hrms_runtime'; EXECUTE 'DROP ROLE hrms_runtime'; END IF; END $$"))
    _alembic("upgrade", "head")
    yield


@pytest.fixture
def S(migrated):
    maker = sessionmaker(bind=_engine())
    yield maker


def _world(Session):
    """A company with the module on, a site, a store, a storekeeper, two buyers, an employee and a pen."""
    import app.models  # noqa: F401
    from app.models.department import Department
    from app.models.employee import Employee
    from app.models.location import Location
    from app.models.org import LegalEntity
    from app.services import supplies_catalogue as cat
    db = Session()
    tag = datetime.utcnow().strftime("%H%M%S%f")
    ent = LegalEntity(name=f"Acme {tag}", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules={"modules_on": ["supplies"]})
    db.add(ent)
    db.flush()
    site = Location(name=f"Pune {tag}", timezone="Asia/Kolkata", entity_id=ent.id, is_active=True)
    dept = Department(name=f"Admin {tag}")
    db.add_all([site, dept])
    db.flush()

    def emp(n, role="employee"):
        e = Employee(name=f"{n} {tag}", email=f"{n.lower()}{tag}@x.test", hashed_password="x", role=role,
                     location_id=site.id, is_active=True)
        db.add(e)
        db.flush()
        return e
    hr, sam, bina, bobby, eva = emp("Hr", "admin"), emp("Sam"), emp("Bina"), emp("Bobby"), emp("Eva")
    db.commit()
    store = cat.save_store(db, hr, None, {"location_id": site.id, "name": "Store", "department_id": dept.id})["id"]
    cat.grant(db, hr, {"employee_id": sam.id, "role": "storekeeper", "store_id": store})
    cat.grant(db, hr, {"employee_id": bina.id, "role": "buyer", "entity_id": ent.id})
    cat.grant(db, hr, {"employee_id": bobby.id, "role": "buyer", "entity_id": ent.id})
    sup = cat.save_supplier(db, bina, None, {"entity_id": ent.id, "name": "Paper Mart"})["id"]
    pen = cat.save_item(db, bina, None, {"entity_id": ent.id, "code": "PEN", "name": "Pen", "price": 12,
                                         "supplier_id": sup})["id"]
    ids = dict(ent=ent.id, site=site.id, dept=dept.id, hr=hr.id, sam=sam.id, bina=bina.id, bobby=bobby.id,
               eva=eva.id, store=store, sup=sup, pen=pen)
    db.close()
    return ids


def _get(db, model, oid):
    return db.query(model).execution_options(skip_scope=True).filter(model.id == oid).one()


def _approved_request(Session, w, qty):
    from app.models.employee import Employee
    from app.services import supplies_requests as reqs
    db = Session()
    r = reqs.send(db, _get(db, Employee, w["eva"]), {"store_id": w["store"], "lines": [{"item_id": w["pen"], "qty": qty}]})
    db.close()
    return r                                              # Eva has no manager: straight to the store


def _opening(Session, w, qty):
    from app.models.employee import Employee
    from app.services import supplies_stock as stock
    db = Session()
    stock.post(db, _get(db, Employee, w["sam"]), [{"store_id": w["store"], "item_id": w["pen"], "kind": "opening",
                                                   "qty": Decimal(qty), "unit_cost": Decimal(12), "currency": "INR"}])
    db.commit()
    db.close()


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with _engine().connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    ours = [d for d in diff if "supply_" in str(d)]
    assert not ours, ours


def test_the_ledger_refuses_update_delete_and_truncate_and_a_delete_stops_at_the_foreign_key(S):
    w = _world(S)
    _opening(S, w, 5)
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        for sql in ("UPDATE supply_ledger SET qty = 99", "DELETE FROM supply_ledger", "TRUNCATE supply_ledger"):
            with pytest.raises(DBAPIError) as e:
                c.execute(text(sql))
            assert "append-only" in str(e.value)
        with pytest.raises(IntegrityError):                # 23503: the history keeps the person
            c.execute(text("DELETE FROM employees WHERE id = :i"), {"i": w["sam"]})
    assert _one("SELECT count(*) FROM supply_ledger WHERE store_id = :s", s=w["store"]) == 1


def test_the_runtime_login_cannot_change_the_ledger(S):
    from app import db_roles
    w = _world(S)
    _opening(S, w, 3)
    out = db_roles.setup(PG, RUNTIME_PW)
    assert out["ready"], out
    with _engine(db_roles.runtime_url(PG, RUNTIME_PW), isolation_level="AUTOCOMMIT").connect() as c:
        assert c.execute(text("SELECT count(*) FROM supply_ledger")).scalar() >= 1
        assert not c.execute(text("SELECT has_table_privilege('supply_ledger', 'UPDATE') "
                                  "OR has_table_privilege('supply_ledger', 'DELETE')")).scalar()
        assert c.execute(text("SELECT has_table_privilege('supply_ledger', 'INSERT')")).scalar()


def _race(first, second, hold=0.8):
    """first() runs and keeps its transaction open; second() starts in a thread (it must wait); first commits."""
    out = {}

    def run():
        try:
            out["value"] = second()
        except Exception as e:  # noqa: BLE001
            out["error"] = e
    db = first()
    t = threading.Thread(target=run)
    t.start()
    time.sleep(hold)
    waited = t.is_alive()
    db.commit()
    db.close()
    t.join(20)
    return waited, out


def test_two_sessions_never_issue_the_last_unit_twice(S):
    from app.models.employee import Employee
    from app.services import supplies_requests as reqs
    w = _world(S)
    _opening(S, w, 1)
    one, two = _approved_request(S, w, 1), _approved_request(S, w, 1)

    def first():
        db = S()
        from app.services import supplies_stock as stock
        stock.post(db, _get(db, Employee, w["sam"]), [{"store_id": w["store"], "item_id": w["pen"], "kind": "issue",
                                                       "qty": Decimal(-1), "currency": "INR", "request_id": one["id"],
                                                       "request_line_id": one["lines"][0]["id"],
                                                       "issued_to_id": w["eva"]}], check=False)
        return db

    def second():
        db = S()
        try:
            return reqs.issue(db, _get(db, Employee, w["sam"]), two["id"], [{"id": two["lines"][0]["id"], "qty": 1}])
        finally:
            db.close()
    waited, out = _race(first, second)
    assert waited and getattr(out.get("error"), "code", None) == "not_enough_stock", out
    assert _one("SELECT sum(qty) FROM supply_ledger WHERE store_id = :s", s=w["store"]) == 0


def _suggested(S, w, qty):
    from app.models.supplies import SupplyItem, SupplyStore
    from app.services import supplies_access as acc
    from app.services import supplies_orders as orders
    db = S()
    store = _get(db, SupplyStore, w["store"])
    ln = orders.add_suggestion(db, store, acc.entity_of_store(db, store), _get(db, SupplyItem, w["pen"]),
                               Decimal(qty), "test", None, "manual")
    oid = ln.order_id
    db.commit()
    db.close()
    return oid


def _budget(S, w, amount):
    from app.models.employee import Employee
    from app.services import supplies_access as acc
    from app.services import supplies_orders as orders
    db = S()
    ent = acc.entity(db, w["ent"])
    month = acc.month_start(acc.local_today(ent)).strftime("%Y-%m")
    orders.save_budget(db, _get(db, Employee, w["bina"]), {"entity_id": w["ent"], "department_id": w["dept"],
                                                           "months": [month], "amount": amount})
    db.close()


def _approver(S, w, who, oid, keep_open=False):
    from app.models.employee import Employee
    from app.services import supplies_orders as orders

    def go():
        db = S()
        if keep_open:                                     # the first approval, its transaction left open
            real_commit, db.commit = db.commit, (lambda: None)
            orders.approve(db, _get(db, Employee, w[who]), oid)
            db.commit = real_commit
            return db
        try:
            return orders.approve(db, _get(db, Employee, w[who]), oid)
        finally:
            db.close()
    return go


def test_one_order_is_approved_once(S):
    w = _world(S)
    _budget(S, w, 1000)
    oid = _suggested(S, w, 10)
    waited, out = _race(_approver(S, w, "bina", oid, keep_open=True), _approver(S, w, "bobby", oid))
    assert waited and getattr(out.get("error"), "code", None) == "order_not_open", out


def test_two_orders_never_overspend_one_budget(S):
    w = _world(S)
    _budget(S, w, 150)
    a, b = _suggested(S, w, 10), None
    from app.models.supplies import SupplyOrder
    db = S()                                              # a second order of the same store and department
    o = SupplyOrder(entity_id=w["ent"], store_id=w["store"], supplier_id=w["sup"], status="suggested",
                    source="manual", department_id=w["dept"], currency="INR", raised_by=w["sam"],
                    raised_at=datetime.utcnow(), total=Decimal(120))
    from app.models.supplies import SupplyOrderLine
    o.lines.append(SupplyOrderLine(item_id=w["pen"], qty=Decimal(10), price=Decimal(12)))
    db.add(o)
    db.commit()
    b = o.id
    db.close()
    waited, out = _race(_approver(S, w, "bina", a, keep_open=True), _approver(S, w, "bobby", b))
    assert waited and getattr(out.get("error"), "code", None) == "over_budget", out


def test_down_and_up_again(migrated):
    _alembic("downgrade", DOWN)
    assert _one("SELECT to_regclass('public.supply_ledger') IS NULL")
    assert _one("SELECT count(*) FROM pg_proc WHERE proname = 'hrms_supply_ledger_append_only'") == 0
    _alembic("upgrade", "head")
    assert _one("SELECT count(*) FROM pg_trigger WHERE tgname = 'supply_ledger_append_only'") == 1
