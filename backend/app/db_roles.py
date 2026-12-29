"""
§66 phase 6: the running app's own database login, so the audit log is append-only for it.

  hrms_runtime   LOGIN, owns nothing, no superuser: SELECT / INSERT / UPDATE / DELETE on the tables, but only
                 SELECT / INSERT on the AUDIT_TABLES; old audit rows go only through hrms_audit_trim()
                 (the migration's SECURITY DEFINER function, which refuses anything newer than 7 years)
  the owner      DATABASE_URL (hr_user, or hrms_app on the client stacks): migrations, seed and this module

    python -m app.db_roles setup             as the owner, at every start (backend/Dockerfile): the login, its grants
    python -m app.db_roles exec -- CMD ...   CMD as hrms_runtime: DATABASE_URL replaced, the owner's password left
                                             out of its environment; as before when the login is not ready
    python -m app.db_roles status            what this shell's login and the app's login may do to the audit log

RUNTIME_DB_PASSWORD empty, or not PostgreSQL: nothing changes (the app runs as DATABASE_URL; System health warns).
A login the owner can't create (no CREATEROLE, e.g. hrms_app on a client's server) is made once with deploy/db/runtime-role.sh.
"""
from __future__ import annotations

import os
import sys
import time
from urllib.parse import quote, urlsplit, urlunsplit

ROLE = "hrms_runtime"
AUDIT_TABLES = ("audit_logs", "audit_digests", "audit_chain_anchors")   # §78 H: the chain's trim anchors too
TRIM_FUNCTION = "hrms_audit_trim(timestamp without time zone, text[])"
READY_WAIT_SECONDS = 60


def is_postgres(url: str) -> bool:
    return str(url).startswith(("postgresql", "postgres:"))


def runtime_url(owner_url: str, password: str) -> str:
    parts = urlsplit(owner_url)
    host = parts.hostname or ""
    host = f"[{host}]" if ":" in host else host
    port = f":{parts.port}" if parts.port else ""
    return urlunsplit((parts.scheme, f"{ROLE}:{quote(password, safe='')}@{host}{port}", parts.path, parts.query,
                       parts.fragment))


def _engine(url: str):
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool
    return create_engine(url, poolclass=NullPool, isolation_level="AUTOCOMMIT", hide_parameters=True,
                         connect_args={"connect_timeout": 5})


def _verifier(c, password: str) -> str:
    """The password hashed here as the server stores it (SCRAM), so the plain one never reaches the server's logs."""
    try:
        from psycopg2.extensions import encrypt_password
        return encrypt_password(password, ROLE, c.connection.dbapi_connection)
    except Exception:  # noqa: BLE001  (another driver: the server hashes it)
        return password


def setup(owner_url: str | None = None, password: str | None = None) -> dict:
    """The runtime login and its grants, as the owner. Never prints or returns a password."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from app.core.config import settings
    owner_url = owner_url or settings.DATABASE_URL
    password = settings.RUNTIME_DB_PASSWORD if password is None else password
    if not password or not is_postgres(owner_url):
        return {"ready": False, "reason": "RUNTIME_DB_PASSWORD is not set" if is_postgres(owner_url) else "not PostgreSQL"}
    out = {"ready": False, "created": False, "password_set": False, "skipped": []}
    with _engine(owner_url).connect() as c:
        me, can_create = c.execute(text("SELECT current_user, rolsuper OR rolcreaterole FROM pg_roles "
                                        "WHERE rolname = current_user")).first()
        if me == ROLE:
            return {**out, "reason": "DATABASE_URL is the runtime login: set it to the owner's login"}
        exists = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": ROLE}).first() is not None
        if can_create:
            if not exists:
                c.execute(text(f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"))
                out["created"] = exists = True
            c.execute(text(f"ALTER ROLE {ROLE} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
                           "PASSWORD :pw"), {"pw": _verifier(c, password)})
            out["password_set"] = True
        if not exists:
            return {**out, "reason": f"{me} can't create logins: run deploy/db/runtime-role.sh once"}
        dbname = c.execute(text("SELECT current_database()")).scalar()
        have = {r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))}
        steps = [f'GRANT CONNECT ON DATABASE "{dbname}" TO {ROLE}',
                 f"GRANT USAGE ON SCHEMA public TO {ROLE}",
                 f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}",
                 f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {ROLE}",
                 f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {ROLE}",
                 f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {ROLE}"]
        audit = [t for t in AUDIT_TABLES if t in have]
        if audit:
            steps.append(f"REVOKE UPDATE, DELETE, TRUNCATE ON {', '.join(audit)} FROM {ROLE}")
        if "alembic_version" in have:
            steps.append(f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON alembic_version FROM {ROLE}")
        if "supply_ledger" in have:                       # §76: the stock ledger is append-only too
            steps.append(f"REVOKE UPDATE, DELETE, TRUNCATE ON supply_ledger FROM {ROLE}")
        if c.execute(text("SELECT to_regprocedure(:f)"), {"f": TRIM_FUNCTION}).scalar():
            steps.append(f"GRANT EXECUTE ON FUNCTION {TRIM_FUNCTION} TO {ROLE}")
        for sql in steps:
            try:
                c.execute(text(sql))
            except DBAPIError as e:
                out["skipped"].append(f"{sql.split(' ON ')[0]}: {type(e.orig).__name__}")
    out["ready"] = ready(runtime_url(owner_url, password), wait=0)
    return out


def ready(url: str, wait: float = READY_WAIT_SECONDS) -> bool:
    """Can this login connect and use the tables (its grants made)? Tries again for `wait` seconds."""
    from sqlalchemy import text
    deadline = time.monotonic() + wait
    while True:
        try:
            with _engine(url).connect() as c:
                if c.execute(text("SELECT has_table_privilege('employees', 'SELECT') "
                                  "AND has_table_privilege('audit_logs', 'INSERT')")).scalar():
                    return True
        except Exception:  # noqa: BLE001  (no such login yet, a wrong password, the database starting)
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(3)


def audit_protection(db) -> dict:
    """What the login this process uses may do to the audit log: the real test, not the settings."""
    from sqlalchemy import text
    if not is_postgres(str(db.get_bind().url)):
        return {"protected": False, "status": "na", "login": None, "trigger": False,
                "message": "Not PostgreSQL: the database can't protect the audit log here"}
    try:
        row = db.execute(text(
            "SELECT current_user, (SELECT rolsuper FROM pg_roles WHERE rolname = current_user), "
            "COALESCE((SELECT tableowner = current_user FROM pg_tables WHERE schemaname = 'public' "
            "AND tablename = 'audit_logs'), false), "
            "has_table_privilege('audit_logs', 'UPDATE') OR has_table_privilege('audit_logs', 'DELETE') "
            "OR has_table_privilege('audit_logs', 'TRUNCATE') OR has_table_privilege('audit_digests', 'UPDATE') "
            "OR has_table_privilege('audit_digests', 'DELETE') "
            "OR CASE WHEN to_regclass('public.audit_chain_anchors') IS NULL THEN false ELSE "    # §78 H
            "has_table_privilege('audit_chain_anchors', 'UPDATE') OR has_table_privilege('audit_chain_anchors', 'DELETE') "
            "END, "
            "EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'audit_logs_append_only' AND NOT tgisinternal)")).first()
    except Exception:  # noqa: BLE001
        db.rollback()
        return {"protected": False, "status": "unknown", "login": None, "trigger": False,
                "message": "Could not check the audit log's protection"}
    login, superuser, owner, may_change, trigger = row
    protected = not (superuser or owner or may_change)
    why = ("a superuser" if superuser else "the tables' owner" if owner else "allowed to change audit rows")
    return {"protected": protected, "status": "ok" if protected else "warn", "login": login, "trigger": bool(trigger),
            "message": (f"The app's login ({login}) can only add and read audit rows" if protected else
                        f"The app's login ({login}) is {why}: set RUNTIME_DB_PASSWORD (RUNBOOK: Audit log)")}


def exec_runtime(argv: list[str]) -> None:
    """Start `argv` with the runtime login when it is ready, else as before (with a warning)."""
    from app.core.config import settings
    env = dict(os.environ)
    url = settings.DATABASE_URL
    if settings.RUNTIME_DB_PASSWORD and is_postgres(url):
        rt = runtime_url(url, settings.RUNTIME_DB_PASSWORD)
        if ready(rt):
            env["DATABASE_URL"] = rt
            for k in ("POSTGRES_PASSWORD", "PGPASSWORD"):
                env.pop(k, None)
            print(f"[db] running as {ROLE}: the audit log is append-only for the app", flush=True)
        else:
            print(f"[db] {ROLE} is not ready (python -m app.db_roles setup): running as the owner", flush=True)
    os.execvpe(argv[0], argv, env)


def _main(args: list[str]) -> int:
    cmd = args[0] if args else "status"
    if cmd == "setup":
        try:
            r = setup()
        except Exception as e:  # noqa: BLE001  (the app still starts, as the owner; System health warns)
            r = {"ready": False, "reason": f"setup failed ({type(e).__name__})"}
        print("[db] " + ("runtime login ready" if r.get("ready") else f"runtime login not used: {r.get('reason')}")
              + (f"; skipped: {', '.join(r['skipped'])}" if r.get("skipped") else ""), flush=True)
        return 0
    if cmd == "exec":
        rest = args[1:]
        if rest[:1] == ["--"]:
            rest = rest[1:]
        if not rest:
            print("usage: python -m app.db_roles exec -- CMD ...", file=sys.stderr)
            return 2
        exec_runtime(rest)
        return 0
    if cmd == "status":
        from sqlalchemy.orm import Session

        from app.core.config import settings
        from app.core.database import SessionLocal
        with SessionLocal() as db:
            print("[db] this shell's login:", audit_protection(db), flush=True)
        # `docker exec` gets the container's owner URL, not the one exec_runtime gave the app
        if settings.RUNTIME_DB_PASSWORD and is_postgres(settings.DATABASE_URL):
            with Session(_engine(runtime_url(settings.DATABASE_URL, settings.RUNTIME_DB_PASSWORD))) as db:
                print("[db] the app's login:", audit_protection(db), flush=True)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
