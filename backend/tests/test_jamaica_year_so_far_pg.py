"""§83 on a real PostgreSQL 16 (skipped without PG_TEST_URL): ytd_figures.social_items matches the model, an imported
Jamaican month's lines round-trip, and the migration goes down and up again.

    PG_TEST_URL=postgresql://postgres:<pw>@127.0.0.1:<port>/hrms_merge pytest tests/test_jamaica_year_so_far_pg.py -v

The database must be a throwaway one (its schema is dropped and rebuilt).
"""
import pytest
from sqlalchemy.orm import sessionmaker

from test_jamaica_pg import PG, _alembic, _engine, _one  # noqa: F401  (PG: the skip below)

pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
DOWN = "70edb1219965"                  # main's head before §83 (§80)


def _column() -> int:
    return _one("SELECT count(*) FROM information_schema.columns WHERE table_name = 'ytd_figures' "
                "AND column_name = 'social_items'")


@pytest.fixture(scope="module")
def migrated():
    from sqlalchemy import text
    with _engine(isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN "
                       "EXECUTE 'DROP OWNED BY hrms_runtime'; EXECUTE 'DROP ROLE hrms_runtime'; END IF; END $$"))
    _alembic("upgrade", DOWN)
    assert _column() == 0
    _alembic("upgrade", "head")
    return True


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with _engine().connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    assert not [d for d in diff if "social_items" in str(d)], diff          # ix_ytd_figures_id: older than §83
    assert _column() == 1


def test_an_imported_month_round_trips(migrated):
    from app.models.employee import Employee
    from app.models.payroll import YtdFigure
    lines = [{"code": "paye", "label": "PAYE income tax", "employee": 30000.0, "employer": 0.0, "wage": 276000.0}]
    Session = sessionmaker(bind=_engine())
    with Session() as s:
        e = Employee(name="Marcia Brown", email="marcia.ytd.pg@example.test", hashed_password="x", role="employee")
        s.add(e)
        s.flush()
        s.add(YtdFigure(employee_id=e.id, year=2026, month=1, gross=300000, social_items=lines, source="import"))
        s.add(YtdFigure(employee_id=e.id, year=2026, month=2, gross=30000, tds=500))          # India's row: no lines
        s.commit()
        rows = {f.month: f for f in s.query(YtdFigure).filter_by(employee_id=e.id)}
        assert rows[1].social_items == lines and rows[2].social_items is None


def test_down_and_up_again(migrated):
    _alembic("downgrade", DOWN)
    assert _column() == 0
    _alembic("upgrade", "head")
    assert _column() == 1
