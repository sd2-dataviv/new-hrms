"""§66 phase 6 on a real PostgreSQL 16 (skipped without PG_TEST_URL): the migration seals old plain IDs and opens
them again on downgrade, keyed account hashes, no model differences, the runtime login can't change audit rows,
the trigger, the trim function's 7-year floor, the audit protection check. After it, 752eb7d96f80 (the Gulf IBAN
follow-ups): the plain debit_iban copy gone from the setting, the Gulf line fingerprints keyed.

    PG_TEST_URL=postgresql://hr_user:<pw>@127.0.0.1:55432/hr_manager pytest tests/test_pg_hardening_66_6.py -v

The database must be a throwaway one (its schema is dropped and rebuilt). hr_user must be its superuser.
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

PG = os.environ.get("PG_TEST_URL", "")
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not PG.startswith("postgresql"), reason="PG_TEST_URL not set")]
BACKEND = Path(__file__).resolve().parent.parent
RUNTIME_PW = "runtime-test-password-123"
PREV = "d6f8b0c2e4a7"                  # the migration before §72's (§73's, since the merge into main)
HARDENING = "c4e6a8b0d2f4"             # §72's; §74-§76 and the Gulf IBAN follow-ups come after it
GULF_IBAN, GULF_WPS = "SA0380000000608010167519", "LC123"          # Asha's WPS ID as §72 normalised it
GULF_PLAIN = hashlib.sha256(f"{GULF_IBAN}|RJHI|{GULF_WPS}".encode()).hexdigest()
GULF_OLD = hashlib.sha256(f"SA0000000000000000000000|RJHI|{GULF_WPS}".encode()).hexdigest()


def _alembic(*args):
    env = {**os.environ, "DATABASE_URL": PG}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-4000:]
    return r


def _engine(url=PG):
    return create_engine(url, poolclass=NullPool, isolation_level="AUTOCOMMIT")


def _one(sql, url=PG, **p):
    with _engine(url).connect() as c:
        return c.execute(text(sql), p).scalar()


def _insert(c, table, **values):
    """INSERT with the values given; every other NOT NULL column without a default gets a plain value."""
    cols = c.execute(text("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = :t "
                          "AND is_nullable = 'NO' AND column_default IS NULL"), {"t": table}).all()
    fill = {"boolean": "false", "integer": "0", "double precision": "0", "bigint": "0", "date": "CURRENT_DATE",
            "timestamp without time zone": "now()", "json": "'{}'", "jsonb": "'{}'"}
    parts = {k: f":{k}" for k in values}
    for name, kind in cols:
        if name not in parts and name != "id":
            parts[name] = fill.get(kind, "'x'")
    sql = f"INSERT INTO {table} ({', '.join(parts)}) VALUES ({', '.join(parts.values())}) RETURNING id"
    return c.execute(text(sql), values).scalar()


@pytest.fixture(scope="module")
def migrated():
    with _engine().connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN "
                       "EXECUTE 'DROP OWNED BY hrms_runtime'; EXECUTE 'DROP ROLE hrms_runtime'; END IF; END $$"))
    _alembic("upgrade", PREV)
    with _engine().connect() as c:                       # plain values as an older version kept them
        from app.core.fieldcrypt import seal_str
        ids = [_insert(c, "employees", name=n, email=f"{n.lower()}@x.test", hashed_password="x", role="employee",
                       is_active=True) for n in ("Asha", "Ravi")]
        _insert(c, "employee_statutory", employee_id=ids[0], uan="100200300400", pf_number="mh/ban/1",
                esic_ip="3100123456", pan="abcde1234f", wps_person_id="lc 123", bank_account=seal_str("123456789012"),
                bank_ifsc="HDFC0001234", payment_mode="bank",
                bank_hash=hashlib.sha256(b"123456789012|HDFC0001234").hexdigest())
        _insert(c, "payees", kind="freelancer", name="Acme", pan="AAACA1234Q", payee_type="company",
                category="contractor", is_active=True)
        _insert(c, "company_bank_accounts", account_number="5020 0012345678", provider="none", rzp_mode="test",
                per_person_limit=1, per_batch_limit=1, verify_accounts=False)
        c.execute(text("INSERT INTO tax_declarations (employee_id, fy, regime, regime_unlocked, items, senior_self, "
                       "senior_parents, rent, status) VALUES (:e, '2026-27', 'old', false, '{}', false, false, "
                       "CAST(:r AS JSON), 'draft')"), {"e": ids[0], "r": json.dumps({"landlord_pan": "ZZZZZ9999Z"})})
        c.execute(text("INSERT INTO audit_logs (action, details, timestamp, status) VALUES "
                       "('old', '{}', now() - interval '8 years', 'success'), ('new', '{}', now(), 'success')"))
    _alembic("upgrade", HARDENING)
    with _engine().connect() as c:
        _gulf_as_before_the_follow_ups(c, ids)
    _alembic("upgrade", "head")
    yield ids


def _gulf_as_before_the_follow_ups(c, ids):
    """Two Gulf companies as main kept them before 752eb7d96f80: the plain debit_iban copy in the setting (B's
    account has no IBAN), a batch line with a plain SHA-256 fingerprint and one whose account changed since."""
    from app.core.fieldcrypt import seal_str
    ents = [_insert(c, "legal_entities", name=n, country="SA", currency="SAR", payroll_pack="ksa")
            for n in ("Gulf A", "Gulf B")]
    for ent, iban in zip(ents, (seal_str(GULF_IBAN), None)):
        _insert(c, "company_bank_accounts", entity_id=ent, account_number=iban, provider="none", rzp_mode="test",
                per_person_limit=1, per_batch_limit=1, verify_accounts=False)
    c.execute(text("INSERT INTO app_settings (key, value, updated_at) VALUES ('gulf_bank_files', :v, now())"),
              {"v": json.dumps({str(ents[0]): {"debit_iban": GULF_IBAN, "mol_id": "7-1"},
                                str(ents[1]): {"debit_iban": "sa44 2000 0001 2345 6789 1234"}})})
    c.execute(text("UPDATE employee_statutory SET iban = :i WHERE employee_id = :e"),
              {"i": seal_str(GULF_IBAN), "e": ids[0]})
    b = _insert(c, "payout_batches", source="month", mode="file", status="approved", currency="SAR",
                entity_id=ents[0], created_by=ids[0])
    for name, h in (("Asha", GULF_PLAIN), ("Asha moved", GULF_OLD)):
        _insert(c, "payout_lines", batch_id=b, employee_id=ids[0], name=name, amount=10, status="ready",
                bank_code="RJHI", account_hash=h)


def test_old_values_are_sealed_and_hashes_keyed(migrated):
    for col in ("uan", "pf_number", "esic_ip", "pan", "wps_person_id"):
        assert _one(f"SELECT {col} FROM employee_statutory").startswith("enc1:"), col
    assert _one("SELECT pan FROM payees").startswith("enc1:")
    assert _one("SELECT account_number FROM company_bank_accounts WHERE entity_id IS NULL").startswith("enc1:")
    assert "_enc" in json.dumps(_one("SELECT rent FROM tax_declarations"))
    from app.core.fieldcrypt import lookup_hash, open_str
    assert open_str(_one("SELECT wps_person_id FROM employee_statutory")) == "LC123"  # spaces out, upper case
    assert open_str(_one("SELECT pan FROM employee_statutory")) == "ABCDE1234F"        # upper case
    india = "SELECT account_number FROM company_bank_accounts WHERE entity_id IS NULL"
    assert open_str(_one(india)) == "50200012345678"
    assert _one("SELECT bank_hash FROM employee_statutory") == lookup_hash("123456789012|HDFC0001234")


def test_gulf_follow_ups_drop_the_plain_iban_and_key_the_gulf_lines(migrated):
    from app.core.fieldcrypt import lookup_hash, open_str
    from app.services.payouts import _ghash
    saved = json.loads(_one("SELECT value FROM app_settings WHERE key = 'gulf_bank_files'"))
    assert sorted(saved.values(), key=len) == [{}, {"mol_id": "7-1"}]                  # no plain IBAN left
    acct = ("SELECT a.account_number FROM company_bank_accounts a JOIN legal_entities e ON e.id = a.entity_id "
            "WHERE e.name = :n")
    assert open_str(_one(acct, n="Gulf A")) == GULF_IBAN
    assert _one(acct, n="Gulf B").startswith("enc1:")                                 # B had none: the copy, sealed
    assert open_str(_one(acct, n="Gulf B")) == "SA4420000001234567891234"
    keyed = _one("SELECT account_hash FROM payout_lines WHERE name = 'Asha'")
    assert keyed == lookup_hash(f"{GULF_IBAN}|RJHI|{GULF_WPS}") == _ghash(GULF_IBAN, "RJHI", GULF_WPS) != GULF_PLAIN
    assert _one("SELECT account_hash FROM payout_lines WHERE name = 'Asha moved'") == GULF_OLD   # changed: kept


def test_no_model_differences(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    import app.models  # noqa: F401
    from app.core.database import Base
    with create_engine(PG, poolclass=NullPool).connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    def old_pk_index(d):          # before §66 phase 6: index=True on a primary key the first migration left out
        return isinstance(d, tuple) and d[0] == "add_index" and d[1].name == f"ix_{d[1].table.name}_id"
    ours = [d for d in diff if any(t in str(d) for t in ("employee_statutory", "payees", "company_bank_accounts",
                                                            "webhook_deliveries", "sso_", "scim_", "saml_",
                                                            "hr_scopes", "role_source", "tax_declarations"))
            and not old_pk_index(d)]
    assert not ours, ours


def test_the_runtime_login_cannot_change_audit_rows(migrated):
    from app import db_roles
    out = db_roles.setup(PG, RUNTIME_PW)
    assert out["ready"] and out["created"], out
    rt = db_roles.runtime_url(PG, RUNTIME_PW)
    with _engine(rt).connect() as c:
        assert c.execute(text("SELECT count(*) FROM employees")).scalar() == 2
        c.execute(text("INSERT INTO audit_logs (action, details, timestamp, status) VALUES ('x', '{}', now(), 'success')"))
        for sql in ("UPDATE audit_logs SET action = 'y'", "DELETE FROM audit_logs", "TRUNCATE audit_logs",
                    "DELETE FROM audit_digests", "DROP TABLE audit_logs", "ALTER TABLE audit_logs DISABLE TRIGGER ALL"):
            with pytest.raises(DBAPIError) as e:
                c.execute(text(sql))
            assert "permission denied" in str(e.value).lower() or "must be owner" in str(e.value).lower(), sql
        with pytest.raises(DBAPIError):                # the floor: nothing newer than 7 years
            c.execute(text("SELECT hrms_audit_trim(CAST(now() - interval '1 year' AS timestamp), ARRAY[]::text[])"))
        n = c.execute(text("SELECT hrms_audit_trim(CAST(now() - interval '7 years 2 days' AS timestamp), "
                           "ARRAY[]::text[])")).scalar()
        assert n == 1
    from sqlalchemy.orm import sessionmaker
    s = sessionmaker(bind=create_engine(rt, poolclass=NullPool))()
    assert db_roles.audit_protection(s)["protected"] is True
    s.close()
    s = sessionmaker(bind=create_engine(PG, poolclass=NullPool))()
    p = db_roles.audit_protection(s)
    assert p["protected"] is False and p["trigger"] is True             # the owner / superuser is not protected
    s.close()


def test_the_trigger_stops_the_owner_by_mistake(migrated):
    with _engine().connect() as c:
        with pytest.raises(DBAPIError) as e:
            c.execute(text("UPDATE audit_logs SET action = 'changed'"))
        assert "append-only" in str(e.value)
        with pytest.raises(DBAPIError):
            c.execute(text("DELETE FROM audit_logs"))


def test_trim_through_the_app_and_pitr_state(migrated):
    from sqlalchemy.orm import sessionmaker

    from app import db_roles
    from app.services import audit_service, monitoring
    db_roles.setup(PG, RUNTIME_PW)
    s = sessionmaker(bind=create_engine(db_roles.runtime_url(PG, RUNTIME_PW), poolclass=NullPool))()
    s.execute(text("INSERT INTO audit_logs (action, details, timestamp, status, resource_type, resource_id) VALUES "
                   "('held', '{}', now() - interval '9 years', 'success', 'employee', '77'), "
                   "('gone', '{}', now() - interval '9 years', 'success', NULL, NULL)"))
    s.commit()
    assert audit_service.trim_audit(s, datetime.utcnow() - timedelta(days=7 * 366), ["77"]) == 1
    assert s.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'held'")).scalar() == 1
    assert monitoring.pitr_state(s)["status"] in ("off", "ok", "failing")
    s.close()


def test_down_and_up_again(migrated):
    _alembic("downgrade", HARDENING)
    assert _one("SELECT account_hash FROM payout_lines WHERE name = 'Asha'") == GULF_PLAIN
    assert _one("SELECT account_hash FROM payout_lines WHERE name = 'Asha moved'") == GULF_OLD
    _alembic("downgrade", PREV)
    from app.core.fieldcrypt import open_str  # noqa: F401
    assert _one("SELECT pan FROM employee_statutory") == "ABCDE1234F"
    assert _one("SELECT account_number FROM company_bank_accounts WHERE entity_id IS NULL") == "50200012345678"
    assert _one("SELECT bank_hash FROM employee_statutory") == hashlib.sha256(b"123456789012|HDFC0001234").hexdigest()
    assert _one("SELECT count(*) FROM pg_trigger WHERE tgname = 'audit_logs_append_only'") == 0
    _alembic("upgrade", "head")
    assert _one("SELECT pan FROM employee_statutory").startswith("enc1:")
