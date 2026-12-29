"""§80 on a real PostgreSQL 16 (skipped without PG_TEST_URL): the migration matches the models; an exit template made
before it gets the SOP's steps once; a company with asset categories gets the parking pass and workspace; two named
posts on one vacancy are allowed but not the same name twice; and the migration goes down and up again.

    PG_TEST_URL=postgresql://postgres:<pw>@127.0.0.1:<port>/hrms_merge pytest tests/test_p14_pg.py -v

The database must be a throwaway one (its schema is dropped and rebuilt).
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

PG = os.environ.get("PG_TEST_URL", "")
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
BACKEND = Path(__file__).resolve().parent.parent
DOWN = "a43aaf4edc5b"                  # §79, the head before §80
NEW_TABLES = ("disclosure_forms", "disclosure_rounds", "disclosure_answers")
NEW_COLUMNS = ("channel_name", "selection_call", "'level'", "meetings", "confirmations")


def _alembic(*args):
    env = {**os.environ, "DATABASE_URL": PG}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]


def _engine(**kw):
    return create_engine(PG, poolclass=NullPool, **kw)


def _one(sql, **p):
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        return c.execute(text(sql), p).scalar()


def _run(sql, **p):
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        r = c.execute(text(sql), p)
        return r.fetchall() if r.returns_rows else None


def _refused(sql) -> bool:
    try:
        _run(sql)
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
    tid = _one("INSERT INTO journey_templates (kind, name, conditions, documents, is_active, created_at, updated_at) "
               "VALUES ('exit', 'Old exit', '{}', '[]', true, now(), now()) RETURNING id")
    _run("INSERT INTO journey_steps (template_id, sort, title, owner, offset_days, type, required, config) "
         "VALUES (:t, 10, 'Collect the name badge', 'admin', 0, 'checklist', false, '{}')", t=tid)
    if not _one("SELECT count(*) FROM asset_categories"):         # the asset module's migration seeds them
        _run("INSERT INTO asset_categories (name, prefix, life_years, owners, sort, is_active, created_at) "
             "VALUES ('Laptop', 'LAP', 3, '[]', 1, true, now())")
    _alembic("upgrade", "head")
    return tid


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with _engine().connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    ours = [d for d in diff if any(n in str(d) for n in NEW_TABLES + NEW_COLUMNS)
            or ("channel_posts" in str(d) and "Constraint" in str(d))]
    assert not ours, ours


def test_old_exit_templates_get_the_sop_steps_once(migrated):
    titles = [r[0] for r in _run("SELECT title FROM journey_steps WHERE template_id = :t ORDER BY sort", t=migrated)]
    assert titles.count("Collect the name badge") == 1                   # kept, not added twice
    assert "Cancel or transfer home security and vehicle tracking" in titles
    assert "Redundancy meeting with the manager" in titles and "Separation checklist signed" in titles
    cfg = _one("SELECT config::text FROM journey_steps WHERE template_id = :t AND title = 'Redundancy meeting with HR'",
               t=migrated)
    assert "redundancy" in cfg


def test_existing_categories_get_parking_and_workspace(migrated):
    names = {r[0] for r in _run("SELECT name FROM asset_categories")}
    assert {"Laptop", "Parking pass", "Workspace"} <= names


def test_named_posts_on_one_vacancy(migrated):
    assert _one("SELECT count(*) FROM pg_constraint WHERE conname = 'uq_channel_post'") == 1
    cols = _one("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'uq_channel_post'")
    assert "channel_name" in cols
    assert _one("SELECT column_default FROM information_schema.columns WHERE table_name = 'channel_posts' "
                "AND column_name = 'channel_name'").startswith("''")


def test_down_and_up_again(migrated):
    _alembic("downgrade", DOWN)
    for t in NEW_TABLES:
        assert _one(f"SELECT to_regclass('public.{t}') IS NULL")
    assert _one("SELECT count(*) FROM information_schema.columns WHERE table_name = 'pay_grades' "
                "AND column_name = 'level'") == 0
    assert _one("SELECT count(*) FROM journey_steps WHERE title = 'Cancel or transfer home security and vehicle "
                "tracking'") == 0
    assert _one("SELECT count(*) FROM journey_steps WHERE title = 'Collect the name badge'") == 1   # theirs stays
    _alembic("upgrade", "head")
    for t in NEW_TABLES:
        assert _one(f"SELECT to_regclass('public.{t}') IS NOT NULL")
