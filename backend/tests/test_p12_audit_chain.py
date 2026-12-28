"""§78 H (ADR 0019): the audit row hash chain, on SQLite (the PostgreSQL lock and two writers: test_p12_pg.py).

  20  every new row stores the previous row's hash and its own; older rows stay unchained
  21  verify: OK, or the first bad row: changed, missing, fork, unchained
  23  the nightly job checks since its last check and its seal mail carries the chain head
  24  retention's trim records an anchor: the chain still verifies
  25  a user agent past 400 characters no longer loses the row and the caller's work
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from starlette.requests import Request

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models import audit_log as model
from app.models.audit_log import GENESIS, AuditChainAnchor, AuditLog, chain_hash
from app.models.employee import Employee
from app.services import audit_chain, audit_service, controls, monitoring
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def _req(agent: str = "pytest") -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"", "client": ("10.0.0.5", 1),
                    "headers": [(b"user-agent", agent.encode())]})


def _rows(db) -> list[AuditLog]:
    return db.query(AuditLog).order_by(AuditLog.id).all()


def _legacy(db, action="legacy", when=None):
    """A row written before the chain (or straight into the table): no hashes."""
    db.execute(text("INSERT INTO audit_logs (action, details, timestamp, status) VALUES (:a, '{}', :t, 'success')"),
               {"a": action, "t": when or datetime.utcnow()})
    db.commit()


def test_every_new_row_is_chained_and_older_rows_stay_as_they_were(db):
    hr = make_employee(db, "Hema", role="admin")
    _legacy(db)
    audit_service.log_action(db, "first", hr.id, {"n": 1, "when": date(2026, 1, 2)}, request=_req())
    audit_service.log_action(db, "second", None, {"list": (1, 2)}, resource_type="employee", resource_id=hr.id)
    legacy, a, b = _rows(db)
    assert legacy.prev_hash is None and legacy.row_hash is None
    assert a.prev_hash == GENESIS and a.row_hash == chain_hash(GENESIS, a) and len(a.row_hash) == 64
    assert b.prev_hash == a.row_hash and b.row_hash == chain_hash(a.row_hash, b)
    assert a.details == {"n": 1, "when": "2026-01-02"} and b.resource_id == str(hr.id)     # as the column keeps them
    db.add_all([AuditLog(action="c1"), AuditLog(action="c2")])                            # two rows in one flush
    db.commit()
    c1, c2 = _rows(db)[-2:]
    assert c1.prev_hash == b.row_hash and c2.prev_hash == c1.row_hash
    db.add(AuditLog(action="rolled back"))
    db.flush()
    db.rollback()
    audit_service.log_action(db, "after", hr.id)
    assert _rows(db)[-1].prev_hash == c2.row_hash                                       # the lost row left no gap
    v = audit_chain.verify_chain(db)
    assert v["ok"] and v["checked"] == 5 and v["from_id"] == a.id and v["last"]["id"] == _rows(db)[-1].id
    assert audit_chain.head(db)["hash"] == _rows(db)[-1].row_hash


def test_verify_finds_a_changed_row(db):
    for i in range(4):
        audit_service.log_action(db, f"row{i}", None, {"i": i})
    rows = _rows(db)
    rows[1].details = {"i": 99}
    db.commit()
    v = audit_chain.verify_chain(db)
    assert not v["ok"] and v["bad"]["id"] == rows[1].id and v["bad"]["reason"] == "changed"
    assert v["checked"] == 1 and v["last"]["id"] == rows[0].id
    rows[1].details = {"i": 1}
    rows[2].row_hash = "a" * 64                                                         # a hash rewritten
    db.commit()
    v = audit_chain.verify_chain(db)
    assert v["bad"]["id"] == rows[2].id and v["bad"]["reason"] == "changed"


def test_verify_finds_a_missing_row_and_a_removed_start(db):
    for i in range(4):
        audit_service.log_action(db, f"row{i}", None, {"i": i})
    rows = _rows(db)
    db.delete(rows[2])
    db.commit()
    v = audit_chain.verify_chain(db)
    assert v["bad"]["id"] == rows[3].id and v["bad"]["reason"] == "missing"
    db.delete(rows[0])                                                                  # the chain's start
    db.commit()
    assert audit_chain.verify_chain(db)["bad"]["id"] == rows[1].id


def test_a_fork_fails_and_verify_names_it(db):
    audit_service.log_action(db, "a")
    audit_service.log_action(db, "b")
    a, b = _rows(db)
    twin = AuditLog(action="twin", details={}, status="success", timestamp=datetime.utcnow(), prev_hash=a.row_hash)
    twin.row_hash = chain_hash(a.row_hash, twin)
    db.add(twin)
    with pytest.raises(IntegrityError):                                                 # the partial unique index
        db.commit()
    db.rollback()
    db.execute(text("DROP INDEX uq_audit_logs_prev_hash"))                              # as if it were removed
    twin = AuditLog(action="twin", details={}, status="success", timestamp=datetime.utcnow(), prev_hash=a.row_hash)
    twin.row_hash = chain_hash(a.row_hash, twin)
    db.add(twin)
    db.commit()
    v = audit_chain.verify_chain(db)
    assert v["bad"]["id"] == twin.id and v["bad"]["reason"] == "fork"


def test_an_unchained_row_is_written_and_reported(db, monkeypatch):
    hr = make_employee(db, "Hema", role="admin")
    audit_service.log_action(db, "a", hr.id)
    monkeypatch.setattr(model, "_chain_head", lambda connection: None)                  # the lock stayed busy
    hr.designation = "Lead"
    audit_service.log_action(db, "busy", hr.id, {"x": 1})
    monkeypatch.undo()
    audit_service.log_action(db, "b", hr.id)
    busy = db.query(AuditLog).filter_by(action="busy").one()
    assert busy.row_hash is None and db.get(Employee, hr.id).designation == "Lead"      # never lost
    v = audit_chain.verify_chain(db)
    assert v["bad"]["id"] == busy.id and v["bad"]["reason"] == "unchained" and v["last"]["id"] == _rows(db)[0].id
    assert audit_chain.verify_chain(db, known={busy.id})["ok"]                          # the chain goes on past it


def test_the_nightly_job_checks_since_its_last_check_and_mails_the_head(db, monkeypatch):
    mails, alerts = [], []
    monkeypatch.setattr(monitoring, "_email", lambda subject, html: mails.append(html) or True)
    monkeypatch.setattr(monitoring, "alert", lambda db, title, msg: alerts.append(title))
    db.add(AuditLog(action="yesterday", timestamp=datetime.utcnow() - timedelta(days=1)))
    db.commit()
    out = controls.nightly(db)
    saved = audit_chain.last_check(db)
    head = saved["head"]
    assert out["chain_intact"] is True and not alerts
    assert mails and head["hash"] in mails[-1] and "Audit row chain head" in mails[-1]
    assert saved["ok"] and saved["full"] and saved["position"]["id"] == head["id"]
    seen = []
    real = audit_chain.verify_chain
    monkeypatch.setattr(audit_chain, "verify_chain", lambda db_, after_id=None, *a: seen.append(after_id)
                        or real(db_, after_id, *a))
    audit_service.log_action(db, "new", None, {"x": 1})
    controls.nightly(db)
    assert seen == [head["id"]] and not alerts                                          # only the rows since
    assert audit_chain.last_check(db)["position"]["id"] == head["id"]                   # today's: again once sealed
    row = db.query(AuditLog).filter_by(action="new").one()
    row.details = {"x": 2}
    db.commit()
    controls.nightly(db)
    assert alerts == ["Audit hash chain broken"]
    assert audit_chain.last_check(db)["bad"]["id"] == row.id
    controls.nightly(db)
    assert alerts == ["Audit hash chain broken"] * 2                                    # found again until dealt with


def test_an_unchained_row_is_alerted_once(db, monkeypatch):
    alerts = []
    monkeypatch.setattr(monitoring, "alert", lambda db, title, msg: alerts.append(title))
    audit_service.log_action(db, "a")
    controls.nightly(db)
    _legacy(db, "straight in")
    audit_service.log_action(db, "b")
    controls.nightly(db)
    controls.nightly(db)
    assert alerts == ["Audit row not chained"]
    straight = db.query(AuditLog).filter_by(action="straight in").one()
    assert audit_chain.last_check(db)["ok"] and audit_chain.last_check(db)["unchained"] == [straight.id]
    assert audit_chain.check(db, full=True)["ok"] and not audit_chain.verify_chain(db)["ok"]   # listed, still named


def test_retention_trim_leaves_a_chain_that_verifies(db):
    held = make_employee(db, "Held", role="employee")
    old = datetime.utcnow() - timedelta(days=8 * 366)
    _legacy(db, "before the chain", old)
    db.add_all([AuditLog(action="old1", timestamp=old), AuditLog(action="old held", timestamp=old,
                                                                 resource_type="employee", resource_id=str(held.id)),
                AuditLog(action="old2", timestamp=old), AuditLog(action="new1", timestamp=datetime.utcnow())])
    db.commit()
    audit_service.log_action(db, "new2")
    assert audit_chain.verify_chain(db)["ok"]
    n = audit_service.trim_audit(db, datetime.utcnow() - timedelta(days=7 * 366), [str(held.id)])
    db.commit()
    assert n == 3 and [r.action for r in _rows(db)] == ["old held", "new1", "new2"]
    anchor = db.query(AuditChainAnchor).one()
    kept, new1 = _rows(db)[0], _rows(db)[1]
    assert anchor.rows == 3 and anchor.links == [[kept.id, kept.prev_hash], [new1.id, new1.prev_hash]]
    v = audit_chain.verify_chain(db)
    assert v["ok"] and v["checked"] == 3
    st = audit_chain.status(db)
    assert st["trim_count"] == 1 and st["started"] is None and st["head"]["id"] == _rows(db)[-1].id
    db.delete(anchor)                                                                   # without it: a break
    db.commit()
    assert audit_chain.verify_chain(db)["bad"]["reason"] == "missing"


def test_a_long_user_agent_keeps_the_row_and_the_callers_work(db):
    hr = make_employee(db, "Hema", role="admin")
    hr.designation = "Head of HR"                                                        # the caller's change
    audit_service.log_action(db, "with a long agent", hr.id, {}, request=_req("Mozilla/5.0 " + "x" * 1000))
    db.expire_all()
    assert db.get(Employee, hr.id).designation == "Head of HR"
    row = db.query(AuditLog).filter_by(action="with a long agent").one()
    assert len(row.user_agent) == 400 and row.row_hash and audit_chain.verify_chain(db)["ok"]
    assert len(AuditLog(ip_address="1" * 60).ip_address) == 45


def test_chain_card_and_verify_now_for_group_hr_and_the_auditor_only(db):
    from app.routers import security_controls
    hr = make_employee(db, "Hema", role="admin")
    auditor = make_employee(db, "Audrey", role="admin")
    auditor.hr_role = "auditor"
    worker = make_employee(db, "Ravi")
    db.commit()
    audit_service.log_action(db, "a", hr.id)
    api = FastAPI()
    api.include_router(security_controls.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    who = {"u": hr}
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    s = c.get("/api/security-controls/audit-chain").json()
    assert s["head"]["id"] == _rows(db)[0].id and s["last_check"] is None and s["started"]["id"] == _rows(db)[0].id
    who["u"] = auditor
    r = c.get("/api/security-controls/audit-chain/verify", params={"full": True}).json()
    assert r["last_check"]["ok"] and r["last_check"]["full"] and r["last_check"]["checked"] == 1
    assert db.query(AuditLog).filter_by(action="audit_chain_verified", performed_by=auditor.id).count() == 1
    who["u"] = worker
    assert c.get("/api/security-controls/audit-chain").status_code == 403
    with pytest.raises(HTTPException):
        controls.ensure_view(db, worker)
