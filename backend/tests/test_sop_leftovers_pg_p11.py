"""§77 on a real PostgreSQL 16 (skipped without PG_TEST_URL): no model differences in what the migration adds; the
new exit steps reach existing exit templates (the pension notice gets more kinds only where HR left it alone); an
install that already hires keeps automatic knock-out rejection; and the migration goes down and up again.

    PG_TEST_URL=postgresql://postgres:<pw>@127.0.0.1:<port>/hrms_merge pytest tests/test_sop_leftovers_pg_p11.py -v

The database must be a throwaway one (its schema is dropped and rebuilt).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

PG = os.environ.get("PG_TEST_URL", "")
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
BACKEND = Path(__file__).resolve().parent.parent
DOWN = "752eb7d96f80"                  # main's head before §77
NEW_TABLES = ("job_template_versions", "job_template_proposals", "privacy_requests")
NEW_COLUMNS = ("resignation_file", "early_reminder_days", "review_date", "internal_employee_id", "min_score")


def _alembic(*args):
    env = {**os.environ, "DATABASE_URL": PG}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]


def _engine():
    return create_engine(PG, poolclass=NullPool, isolation_level="AUTOCOMMIT")


def _sql(sql, **p) -> None:
    with _engine().connect() as c:
        c.execute(text(sql), p)


def _one(sql, **p):
    with _engine().connect() as c:
        return c.execute(text(sql), p).scalar()


def _steps(tid) -> dict:
    with _engine().connect() as c:
        rows = c.execute(text("SELECT title, config FROM journey_steps WHERE template_id = :t"), {"t": tid}).fetchall()
    return {t: (cfg if isinstance(cfg, dict) else json.loads(cfg)) for t, cfg in rows}


@pytest.fixture(scope="module")
def before():
    """The database at main's head, with an exit template (one pension step left alone, one changed by HR) and a
    hiring setting saved without the knock-out choice."""
    with _engine().connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN "
                       "EXECUTE 'DROP OWNED BY hrms_runtime'; EXECUTE 'DROP ROLE hrms_runtime'; END IF; END $$"))
    _alembic("upgrade", DOWN)
    ids = []
    for name in ("Exits", "Exits (Gulf)"):
        ids.append(_one("INSERT INTO journey_templates (kind, name, conditions, documents, is_active, created_at, "
                        "updated_at) VALUES ('exit', :n, '{}', '[]', true, now(), now()) RETURNING id", n=name))
    kinds = (["retirement"], ["retirement", "death"])           # the second: HR changed its kinds
    for tid, k in zip(ids, kinds):
        _sql("INSERT INTO journey_steps (template_id, sort, title, owner, offset_days, required, type, config) "
             "VALUES (:t, 10, 'Pension and insurer exit notice', 'hr', 0, false, 'checklist', :c)",
             t=tid, c=json.dumps({"exit_kinds": k}))
        _sql("INSERT INTO journey_steps (template_id, sort, title, owner, offset_days, required, type, config) "
             "VALUES (:t, 20, 'Handover done', 'manager', 0, true, 'checklist', '{}')", t=tid)
    _sql("INSERT INTO app_settings (key, value, updated_at) VALUES ('recruit', :v, now())",
         v=json.dumps({"auto_screen": True}))
    return ids


@pytest.fixture(scope="module")
def migrated(before):
    _alembic("upgrade", "head")
    return before


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with create_engine(PG, poolclass=NullPool).connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    ours = [d for d in diff if any(n in str(d) for n in NEW_TABLES + NEW_COLUMNS)
            or ("job_templates" in str(d) and ("'version'" in str(d) or "'file'" in str(d)))]
    assert not ours, ours


def test_existing_exit_templates_get_the_new_steps(migrated):
    plain, changed = migrated
    steps = _steps(plain)
    assert {"Transfer or close the company phone number", "Fixed-asset transfer notice to Finance",
            "Share counselling and support information"} <= set(steps)
    assert steps["Share counselling and support information"] == {"exit_kinds": ["redundancy"]}
    assert steps["Transfer or close the company phone number"] == {}
    assert steps["Pension and insurer exit notice"]["exit_kinds"] == ["retirement", "resignation", "termination",
                                                                      "redundancy", "end_of_contract"]
    assert _steps(changed)["Pension and insurer exit notice"] == {"exit_kinds": ["retirement", "death"]}   # HR's


def test_an_install_that_hires_keeps_automatic_rejection(migrated):
    saved = json.loads(_one("SELECT value FROM app_settings WHERE key = 'recruit'"))
    assert saved == {"auto_screen": True, "meera_knockout": True}


def test_down_and_up_again(migrated):
    plain, changed = migrated
    _alembic("downgrade", DOWN)
    for t in NEW_TABLES:
        assert _one(f"SELECT to_regclass('public.{t}') IS NULL")
    assert _one("SELECT count(*) FROM information_schema.columns WHERE table_name = 'job_templates' "
                "AND column_name IN ('version', 'file')") == 0
    assert set(_steps(plain)) == {"Pension and insurer exit notice", "Handover done"}
    assert _steps(plain)["Pension and insurer exit notice"] == {"exit_kinds": ["retirement"]}
    assert _steps(changed)["Pension and insurer exit notice"] == {"exit_kinds": ["retirement", "death"]}
    assert json.loads(_one("SELECT value FROM app_settings WHERE key = 'recruit'")) == {"auto_screen": True}
    _alembic("upgrade", "head")
    assert len(_steps(plain)) == 5
    assert _one("SELECT count(*) FROM information_schema.columns WHERE table_name = 'cameras' "
                "AND column_name = 'min_score'") == 1
