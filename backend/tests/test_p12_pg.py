"""§78 on a real PostgreSQL 16 (skipped without PG_TEST_URL): no model differences in what the migration adds; the
chain's trim anchors are append-only; the partial unique index refuses a fork; four writers at once still make one
unbroken chain; a writer that cannot get the chain lock in time writes its row unchained (never loses it); the
runtime login check covers the anchors; and the migration goes down and up again.

    PG_TEST_URL=postgresql://postgres:<pw>@127.0.0.1:<port>/hrms_merge pytest tests/test_p12_pg.py -v

The database must be a throwaway one (its schema is dropped and rebuilt).
"""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

PG = os.environ.get("PG_TEST_URL", "")
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
BACKEND = Path(__file__).resolve().parent.parent
DOWN = "752eb7d96f80"                  # main's head before §78 (phase 11's 1a9a4798ecac once merged)
NEW_TABLES = ("approval_routes", "approval_flows", "case_restrictions", "review_form_versions", "audit_chain_anchors",
              "bank_statements", "bank_statement_entries", "recruit_campaigns", "recruit_campaign_vacancies")
NEW_COLUMNS = ("'stages'", "approval_step", "approval_history", "prev_hash", "row_hash", "sent_how", "campaign_id",
               "gateway_url", "gateway_secret_enc", "live_path")


def _alembic(*args):
    env = {**os.environ, "DATABASE_URL": PG}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]


def _engine(**kw):
    return create_engine(PG, poolclass=NullPool, **kw)


def _one(sql, **p):
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        return c.execute(text(sql), p).scalar()


def _refused(sql) -> bool:
    try:
        with _engine(isolation_level="AUTOCOMMIT").connect() as c:
            c.execute(text(sql))
    except DBAPIError:
        return True
    return False


@pytest.fixture(scope="module")
def migrated():
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN "
                       "EXECUTE 'DROP OWNED BY hrms_runtime'; EXECUTE 'DROP ROLE hrms_runtime'; END IF; END $$"))
    _alembic("upgrade", DOWN)
    _alembic("upgrade", "head")
    return True


@pytest.fixture()
def Session(migrated):
    return sessionmaker(bind=_engine())


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with _engine().connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    ours = [d for d in diff if any(n in str(d) for n in NEW_TABLES + NEW_COLUMNS)]
    assert not ours, ours


def test_trim_anchors_are_append_only(migrated):
    rid = _one("INSERT INTO audit_chain_anchors (trimmed_before, rows, links, created_at) "
               "VALUES (now(), 0, '[]', now()) RETURNING id")
    assert _refused(f"UPDATE audit_chain_anchors SET rows = 1 WHERE id = {rid}")
    assert _refused(f"DELETE FROM audit_chain_anchors WHERE id = {rid}")
    assert _refused("TRUNCATE audit_chain_anchors")
    assert _one("SELECT count(*) FROM audit_chain_anchors WHERE id = :i", i=rid) == 1


def test_a_fork_is_refused_by_the_index(migrated):
    ins = ("INSERT INTO audit_logs (action, details, timestamp, status, prev_hash, row_hash) "
           "VALUES ('p12_fork_test', '{{}}', now(), 'success', '{p}', '{r}')")
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(ins.format(p="f" * 64, r="a" * 64)))
    assert _refused(ins.format(p="f" * 64, r="b" * 64))
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:           # unchained rows never clash
        for _ in range(2):
            c.execute(text("INSERT INTO audit_logs (action, details, timestamp, status) "
                           "VALUES ('p12_unchained_test', '{}', now(), 'success')"))


def test_four_writers_at_once_make_one_unbroken_chain(Session):
    from app.services import audit_chain, audit_service
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        start = c.execute(text("SELECT COALESCE(max(id), 0) FROM audit_logs")).scalar()
        prev = c.execute(text("SELECT row_hash FROM audit_logs WHERE row_hash IS NOT NULL "
                              "ORDER BY id DESC LIMIT 1")).scalar()
    errors = []

    def writer(n):
        try:
            for i in range(25):
                with Session() as db:
                    audit_service.log_action(db, "p12_chain_test", details={"writer": n, "i": i},
                                             resource_type="test", resource_id=n)
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))
    threads = [threading.Thread(target=writer, args=(k,)) for k in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert not errors, errors
    with Session() as db:
        rows = db.execute(text("SELECT count(*), count(row_hash) FROM audit_logs WHERE action = 'p12_chain_test'")).first()
        assert tuple(rows) == (100, 100)                                 # none lost, none unchained
        r = audit_chain.verify_chain(db, after_id=start, prev=prev) if prev else audit_chain.verify_chain(db)
    assert r["ok"], r
    assert r["checked"] >= 100


def test_a_writer_that_cannot_get_the_lock_writes_unchained(Session):
    """A transaction holding the chain lock longer than the wait (about 2 s): the other row is kept, unchained."""
    from app.models.audit_log import AuditLog
    from app.services import audit_chain, audit_service
    holder = Session()
    holder.add(AuditLog(action="p12_lock_holder", details={}))
    holder.flush()                                                       # takes the lock, keeps it until commit
    done = {}

    def other():
        with Session() as db:
            t0 = time.monotonic()
            audit_service.log_action(db, "p12_lock_waiter", details={})
            done["seconds"] = time.monotonic() - t0
    t = threading.Thread(target=other)
    t.start()
    t.join(30)
    holder.commit()
    holder.close()
    assert 1.5 <= done["seconds"] < 10, done
    with Session() as db:
        w = db.query(AuditLog).filter(AuditLog.action == "p12_lock_waiter").one()
        h = db.query(AuditLog).filter(AuditLog.action == "p12_lock_holder").one()
        assert w.row_hash is None and w.prev_hash is None                # kept, unchained
        assert h.row_hash is not None
        r = audit_chain.verify_chain(db, after_id=h.id - 1, prev=h.prev_hash)
    assert not r["ok"] and r["bad"]["reason"] == "unchained" and r["bad"]["id"] == w.id, r


def test_the_login_check_covers_the_anchors(Session):
    from app.db_roles import audit_protection
    with Session() as db:
        out = audit_protection(db)
    assert out["status"] in ("ok", "warn") and out["protected"] is False   # the test login owns the tables


def test_down_and_up_again(migrated):
    _alembic("downgrade", DOWN)
    for t in NEW_TABLES:
        assert _one(f"SELECT to_regclass('public.{t}') IS NULL")
    assert _one("SELECT count(*) FROM information_schema.columns WHERE table_name = 'audit_logs' "
                "AND column_name IN ('prev_hash', 'row_hash')") == 0
    assert _one("SELECT count(*) FROM pg_trigger WHERE tgname LIKE 'audit_chain_anchors%'") == 0
    assert _one("SELECT count(*) FROM pg_trigger WHERE tgname = 'audit_logs_append_only'") == 1   # §72's stays
    _alembic("upgrade", "head")
    assert _one("SELECT count(*) FROM pg_trigger WHERE tgname LIKE 'audit_chain_anchors%'") == 2
    assert _one("SELECT count(*) FROM pg_indexes WHERE indexname = 'uq_audit_logs_prev_hash'") == 1
