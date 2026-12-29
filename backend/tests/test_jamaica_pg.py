"""§79 on a real PostgreSQL 16 (skipped without PG_TEST_URL): the migration matches the models, a sealed TRN round-trips
and is not stored in the clear, and the migration goes down and up again.

    PG_TEST_URL=postgresql://postgres:<pw>@127.0.0.1:<port>/hrms_merge pytest tests/test_jamaica_pg.py -v

The database must be a throwaway one (its schema is dropped and rebuilt).
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

PG = os.environ.get("PG_TEST_URL", "")
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
BACKEND = Path(__file__).resolve().parent.parent
DOWN = "f9e35230ae45"                  # main's head before §79 (§78)
NEW_COLUMNS = ("trn", "nis_number")


def _alembic(*args):
    env = {**os.environ, "DATABASE_URL": PG}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]


def _engine(**kw):
    return create_engine(PG, poolclass=NullPool, **kw)


def _one(sql, **p):
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        return c.execute(text(sql), p).scalar()


def _columns() -> int:
    return _one("SELECT count(*) FROM information_schema.columns WHERE table_name = 'employee_statutory' "
                "AND column_name IN ('trn', 'nis_number')")


@pytest.fixture(scope="module")
def migrated():
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN "
                       "EXECUTE 'DROP OWNED BY hrms_runtime'; EXECUTE 'DROP ROLE hrms_runtime'; END IF; END $$"))
    _alembic("upgrade", DOWN)
    assert _columns() == 0
    _alembic("upgrade", "head")
    return True


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with _engine().connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    ours = [d for d in diff if "employee_statutory" in str(d) and any(n in str(d) for n in NEW_COLUMNS)]
    assert not ours, ours
    assert _columns() == 2


def test_a_trn_is_sealed_at_rest(migrated):
    from app.models.compliance import EmployeeStatutory
    from app.models.employee import Employee
    Session = sessionmaker(bind=_engine())
    with Session() as s:
        e = Employee(name="Marcia Brown", email="marcia.jm.pg@example.test", hashed_password="x", role="employee")
        s.add(e)
        s.flush()
        s.add(EmployeeStatutory(employee_id=e.id, trn="123456789", nis_number="A123456", payment_mode="bank"))
        s.commit()
        eid = e.id
    raw = _one("SELECT trn FROM employee_statutory WHERE employee_id = :i", i=eid)
    assert raw and "123456789" not in raw
    with Session() as s:
        st = s.query(EmployeeStatutory).filter_by(employee_id=eid).one()
        assert (st.trn, st.nis_number) == ("123456789", "A123456")
        assert s.query(EmployeeStatutory).filter(EmployeeStatutory.trn == "123456789").count() == 1   # exact match


def test_down_and_up_again(migrated):
    _alembic("downgrade", DOWN)
    assert _columns() == 0
    _alembic("upgrade", "head")
    assert _columns() == 2
