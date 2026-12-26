"""§74 on a real PostgreSQL 16 (skipped without PG_TEST_URL): the migration rebuilds the employment history and
the application stage history from older rows, the new tables match the models, down and up again.

    PG_TEST_URL=postgresql://hr_user:<pw>@127.0.0.1:55432/hr_manager pytest tests/test_pg_workforce_p8.py -v

The database must be a throwaway one (its schema is dropped and rebuilt). hr_user must be its superuser.
"""
import json
import os
import re
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from test_pg_hardening_66_6 import _alembic, _engine, _insert

PG = os.environ.get("PG_TEST_URL", "")
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
_MIGRATION = Path(__file__).resolve().parent.parent / "alembic" / "versions" / "9f6c59c97811_succession_workforce_p8.py"
PREV = re.search(r"^down_revision[^=]*=\s*'([0-9a-f]+)'", _MIGRATION.read_text(encoding="utf-8"), re.M).group(1)
TABLES = ("employment_events", "application_stage_events", "critical_roles", "successors", "talent_reviews",
          "talent_review_decisions")


def _rows(sql, **p):
    with _engine().connect() as c:
        return [dict(r) for r in c.execute(text(sql), p).mappings()]


@pytest.fixture(scope="module")
def migrated():
    with _engine().connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN "
                       "EXECUTE 'DROP OWNED BY hrms_runtime'; EXECUTE 'DROP ROLE hrms_runtime'; END IF; END $$"))
    _alembic("upgrade", PREV)
    with _engine().connect() as c:
        ent = _insert(c, "legal_entities", name="Shreeji India", country="IN", currency="INR",
                      timezone="Asia/Kolkata", payroll_pack="india", is_default=True)
        loc = _insert(c, "locations", name="Pune Plant", timezone="Asia/Kolkata", entity_id=ent, is_default=True,
                      is_active=True)
        prod = _insert(c, "departments", name="Production", is_active=True)
        qual = _insert(c, "departments", name="Quality", is_active=True)
        ravi = _insert(c, "employees", name="Ravi", email="ravi@x.test", hashed_password="x", role="employee",
                       is_active=False, employment_type="full_time", employment_status="exited",
                       join_date=date(2024, 1, 15), confirmed_on=date(2024, 7, 15), last_working_day=date(2026, 6, 30),
                       location_id=loc, department_id=qual, department="Quality", designation="Lead")
        asha = _insert(c, "employees", name="Asha", email="asha@x.test", hashed_password="x", role="employee",
                       is_active=True, employment_type="full_time", employment_status="confirmed",
                       join_date=date(2025, 4, 1), location_id=loc, department_id=prod, department="Production")
        asked = _insert(c, "employees", name="Asked", email="asked@x.test", hashed_password="x", role="employee",
                        is_active=False, employment_type="full_time", employment_status="confirmed")
        for d, before, after in ((date(2025, 3, 1), {"department": "Production"}, {"department": "Quality"}),
                                 (date(2025, 9, 1), {"designation": "Operator"}, {"designation": "Lead"})):
            c.execute(text("INSERT INTO job_changes (employee_id, kind, effective_date, before, after, status, source, "
                           "created_at) VALUES (:e, 'transfer', :d, CAST(:b AS JSON), CAST(:a AS JSON), 'applied', "
                           "'manual', now())"), {"e": ravi, "d": d, "b": json.dumps(before), "a": json.dumps(after)})
        _insert(c, "exit_cases", employee_id=ravi, kind="resignation", started_by="employee", status="completed",
                last_day=date(2026, 6, 30), hr_at="2026-05-20 10:00", confidential=False)
        c.execute(text("INSERT INTO audit_logs (action, details, timestamp, status, resource_type, resource_id) "
                       "VALUES ('access_rejected', '{}', now(), 'success', 'employee', :r)"), {"r": str(asked)})
        vac = _insert(c, "vacancies", code="V-1", title="Operator", entity_id=ent, location_id=loc, status="open")
        app_ = _insert(c, "applicants", name="Bina", phone="+919800000001", entity_id=ent)
        appl = _insert(c, "applications", applicant_id=app_, vacancy_id=vac, entity_id=ent, stage="interview",
                       applied_at="2026-10-01 09:00", stage_at="2026-10-09 09:00")
        for at, frm, to in (("2026-10-03 09:00", "applied", "screening"), ("2026-10-09 09:00", "screening",
                                                                           "interview")):
            c.execute(text("INSERT INTO audit_logs (action, details, timestamp, status, resource_type, resource_id) "
                           "VALUES ('application_stage', CAST(:d AS JSON), :t, 'success', 'application', :r)"),
                      {"d": json.dumps({"from": frm, "to": to, "reason": None}), "t": at, "r": str(appl)})
    _alembic("upgrade", "head")
    yield {"ravi": ravi, "asha": asha, "asked": asked, "application": appl, "prod": prod, "qual": qual}


def test_employment_history_is_rebuilt(migrated):
    rows = _rows("SELECT effective_date, kind, after, source, note FROM employment_events WHERE employee_id = :e "
                 "ORDER BY id", e=migrated["ravi"])
    assert rows[0]["kind"] == "hire" and rows[0]["effective_date"] == date(2024, 1, 15)
    assert rows[0]["after"]["department"] == "Production" and rows[0]["after"]["designation"] == "Operator"
    assert rows[0]["after"]["employment_status"] == "probation" and rows[0]["after"]["entity_id"] is not None
    assert [r["effective_date"] for r in rows] == sorted(r["effective_date"] for r in rows)       # date order
    kinds = [(r["kind"], r["effective_date"]) for r in rows]
    assert ("status", date(2024, 7, 15)) in kinds and ("status", date(2026, 5, 20)) in kinds
    assert kinds[-1] == ("leave", date(2026, 7, 1))
    asked = _rows("SELECT kind, after FROM employment_events WHERE employee_id = :e", e=migrated["asked"])
    assert len(asked) == 1 and asked[0]["after"]["employed"] is False
    assert len(_rows("SELECT id FROM employment_events WHERE employee_id = :e", e=migrated["asha"])) == 1


def test_stage_history_is_rebuilt(migrated):
    rows = _rows("SELECT from_stage, to_stage, source FROM application_stage_events WHERE application_id = :a "
                 "ORDER BY at, id", a=migrated["application"])
    assert [(r["from_stage"], r["to_stage"], r["source"]) for r in rows] == [
        (None, "applied", "backfill"), ("applied", "screening", "backfill"), ("screening", "interview", "backfill")]


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with create_engine(PG, poolclass=NullPool).connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    ours = [d for d in diff if any(t in str(d) for t in TABLES)]
    assert not ours, ours


def test_down_and_up_again(migrated):
    _alembic("downgrade", PREV)
    with _engine().connect() as c:
        left = c.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_name = ANY(:t)"),
                         {"t": list(TABLES)}).scalar()
    assert left == 0
    _alembic("upgrade", "head")
    assert _rows("SELECT count(*) AS n FROM employment_events")[0]["n"] > 0
