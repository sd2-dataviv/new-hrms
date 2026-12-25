"""Shared fixtures for the RBAC test suite.

These are integration tests: they run against a live instance (the docker
stack by default) rather than an in-process app, because the guarantees being
protected are end-to-end ones — middleware, dependencies, DB filters and all.

    pytest backend/tests -v
    HR_API_URL=http://localhost:8020 pytest backend/tests -v

IMPORTANT: token fixtures are session-scoped on purpose. /api/auth/login is
rate limited to 10/min per IP, so a function-scoped login fixture would trip
the limiter partway through the run and produce a wall of spurious 429
failures. Logging in once per role per session keeps the suite well inside it.
"""

import os
import time
import uuid
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import String, event
from sqlalchemy.orm import Mapper

from app.models.attendance import is_weekend_day
# --api-report=FILE.html: a Playwright-style HTML report of the tests and their HTTP calls (tests/api_report.py)
from api_report import *  # noqa: E402,F401,F403  (its pytest hooks)

BASE_URL = os.environ.get("HR_API_URL", "http://localhost:8020")

ADMIN = ("admin@company.com", "admin123")
ALICE = ("alice@company.com", "employee123")   # employee, id 2
BOB = ("bob@company.com", "employee123")       # employee, id 3


@event.listens_for(Mapper, "before_insert")
@event.listens_for(Mapper, "before_update")
def _as_strict_as_postgres(mapper, _connection, obj):
    """SQLite stores any length; Postgres refuses the save."""
    for prop in mapper.column_attrs:
        col = prop.columns[0]
        size = getattr(col.type, "length", None)
        if not size or not isinstance(col.type, String):
            continue
        value = obj.__dict__.get(prop.key)
        if isinstance(value, str) and len(value) > size:
            raise AssertionError(f"{col}: {len(value)} characters, the column holds {size}")


@pytest.fixture(autouse=True)
def _payout_files(tmp_path, monkeypatch):
    """Phase 7: the bank files and responses a test stores go to its own temp folder."""
    from app.services import payouts
    monkeypatch.setattr(payouts, "FILES_DIR", str(tmp_path / "payouts"))


def _portal_mode() -> str:
    try:
        return httpx.get(f"{BASE_URL}/api/auth/portal-config", timeout=10).json().get("portal_mode", "all_roles")
    except Exception:
        return "all_roles"


def pytest_collection_modifyitems(config, items):
    """Run each test against the portal mode it was written for.

    PORTAL_MODE=hr_only (the default) refuses sign-in to employees and
    managers, which most of this suite exercises; those tests need a backend
    in PORTAL_MODE=all_roles (see README: `docker-compose.test.yml`).
    Tests marked `hr_only` need the reverse. The mismatch is reported as a
    skip with the reason, never as a silent pass.
    """
    if all(i.get_closest_marker("unit") is not None for i in items):
        return
    mode = _portal_mode()
    for item in items:
        if item.get_closest_marker("unit") is not None:
            continue   # in-process: no live backend, so portal mode is irrelevant
        wants_hr_only = item.get_closest_marker("hr_only") is not None
        if mode == "hr_only" and not wants_hr_only:
            item.add_marker(pytest.mark.skip(
                reason=f"{BASE_URL} is PORTAL_MODE=hr_only; run the full suite against an "
                       "all_roles backend: HR_API_URL=http://localhost:8021 (docker-compose.test.yml)"))
        elif mode != "hr_only" and wants_hr_only:
            item.add_marker(pytest.mark.skip(reason=f"{BASE_URL} is not PORTAL_MODE=hr_only"))


@pytest.fixture(scope="session")
def client():
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as c:
        yield c


def do_login(client, creds) -> dict:
    """Log in, surviving the login rate limiter.

    The suite legitimately logs in more often than a human would, so a fast
    re-run can trip the 10/min limit and produce a wall of spurious failures.
    Rather than weaken the limiter in the deployed app — it is a real control —
    the suite waits out one window and retries.

    Set RATE_LIMIT_ENABLED=false in a CI environment to skip this entirely.
    """
    for attempt in range(2):
        r = client.post("/api/auth/login", json={"email": creds[0], "password": creds[1]})
        if r.status_code == 200:
            return r.json()
        if r.status_code != 429:
            pytest.fail(f"login failed for {creds[0]}: {r.status_code} {r.text[:200]}")
        if attempt == 0:
            time.sleep(61)   # one limiter window
    pytest.fail(
        f"login for {creds[0]} still rate limited after waiting. "
        "Set RATE_LIMIT_ENABLED=false for test runs."
    )


def _token(client, creds) -> str:
    return do_login(client, creds)["access_token"]


@pytest.fixture(scope="session")
def admin_token(client):
    token = _token(client, ADMIN)
    for year in (date.today().year, date.today().year + 1):     # leave needs the year's holiday list
        if not client.get("/api/holidays", headers=auth(token), params={"year": year}).json():
            client.post("/api/holidays", headers=auth(token), json={"date": f"{year}-01-26", "name": "Republic Day"})
    return token


@pytest.fixture(scope="session")
def alice_token(client):
    return _token(client, ALICE)


@pytest.fixture(scope="session")
def bob_token(client):
    return _token(client, BOB)


@pytest.fixture(scope="session")
def admin_id(client, admin_token):
    return client.get("/api/auth/me", headers=auth(admin_token)).json()["id"]


@pytest.fixture(scope="session")
def outsider_id(admin_id):
    """A real employee who does NOT report to Carol (the seeded manager).
    Tests used to pass the non-existent id 5 here, which answered 404 before
    any team-scope check ran — so the boundary was never actually tested."""
    return admin_id


@pytest.fixture(scope="session")
def alice_id(client, alice_token):
    return client.get("/api/auth/me", headers=auth(alice_token)).json()["id"]


@pytest.fixture(scope="session")
def bob_id(client, bob_token):
    return client.get("/api/auth/me", headers=auth(bob_token)).json()["id"]


DB_CONTAINER = os.environ.get("HR_DB_CONTAINER", "hr-postgres")


def run_sql(statement: str) -> None:
    import subprocess
    subprocess.run(["docker", "exec", DB_CONTAINER, "psql", "-U", "hr_user", "-d", "hr_manager", "-v", "ON_ERROR_STOP=1",
                    "-c", statement], capture_output=True, text=True, check=True)


def outbox_code(event: str, candidate_id: int) -> str:
    """A person's own one-time code (the API masks these): read from message_logs in the database."""
    import subprocess
    body = subprocess.run(["docker", "exec", DB_CONTAINER, "psql", "-U", "hr_user", "-d", "hr_manager", "-tAc",
                           f"select body from message_logs where event='{event}' and candidate_id={int(candidate_id)} "
                           "order by id desc limit 1"], capture_output=True, text=True, check=True).stdout
    return body.strip()[:6]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


BACKEND_CONTAINER = os.environ.get("HR_BACKEND_CONTAINER", "hr-backend")
ROOT_EMAIL = "e2e-root@company.com"           # the suites' own root (as e2e/company_kind_50e.spec.js), never a person's
_ROOT = ("import sys, secrets\n"
         "from app.core.database import SessionLocal\n"
         "from app.core.security import hash_password\n"
         "from app.models.system_user import SystemUser\n"
         "from app.services import system_root\n"
         "db = SessionLocal()\n"
         "u = db.query(SystemUser).filter_by(email=sys.argv[1]).first()\n"
         "if u is None:\n"
         "    u = SystemUser(name='E2E Root', email=sys.argv[1], hashed_password=hash_password(secrets.token_urlsafe(24)))\n"
         "    db.add(u)\n"
         "u.is_active, u.password_pending_at = sys.argv[2] == 'on', None\n"
         "db.commit()\n"
         "print(system_root.access_token(u)['access_token'] if u.is_active else 'off')\n")
_root_used = []


def _root_box(state: str) -> str:
    import subprocess
    if BACKEND_CONTAINER == "hrms-e2e-backend-1":
        pytest.skip("never makes a root on the client's live stack (5185)")
    try:
        out = subprocess.run(["docker", "exec", "-w", "/app", BACKEND_CONTAINER, "python", "-c", _ROOT, ROOT_EMAIL, state],
                             capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("no backend container for a system root session")
    lines = out.stdout.strip().splitlines() if out.returncode == 0 else []
    if not lines:
        pytest.skip(f"no system root session from {BACKEND_CONTAINER}")
    return lines[-1].strip()


def root_auth() -> dict:
    """Roadmap 57: headers for /api/system/settings as the suites' system root, made inside the stack's backend
    (the console's sign-in needs an e-mailed code). Switched off when the session ends."""
    token = _root_box("on")
    _root_used.append(True)
    return auth(token)


@pytest.fixture(scope="session", autouse=True)
def _root_off_at_the_end():
    yield
    if _root_used:
        try:
            _root_box("off")
        except BaseException:  # noqa: BLE001  (a skip or a stopped container: nothing to switch off)
            pass


def use_test_messaging(client, **extra) -> dict:
    """The root puts messaging in test mode (nothing leaves the server); returns what it was."""
    h = root_auth()
    before = client.get("/api/system/settings/messaging", headers=h).json()
    r = client.put("/api/system/settings/messaging", headers=h, json={"provider": "test", **extra})
    assert r.status_code == 200, r.text
    return before


# ── Helpers for tests that create data ───────────────────────────────────────
# The suite runs against a persistent database, so anything it creates must be
# unique per run (or cleaned up) — otherwise the second run fails on leftovers
# from the first ("name already exists", "overlaps an existing leave").

def unique_name(prefix: str) -> str:
    """`prefix` plus a short random suffix, e.g. "QA 3f9c2a"."""
    return f"{prefix} {uuid.uuid4().hex[:6]}"


def add_department(client, token: str, name: str) -> str:
    """The department exists before anyone is put in it."""
    r = client.post("/api/departments", headers=auth(token), json={"name": name})
    assert r.status_code in (200, 201, 409), r.text
    return name


def free_weekday(client, token: str, employee_id: int, start: date | None = None) -> date:
    """First weekday on/after `start` not covered by the employee's pending or
    approved leave — the backend rejects overlapping requests. Defaults to
    about a year out, well clear of real leave."""
    taken = [
        (date.fromisoformat(r["start_date"]), date.fromisoformat(r["end_date"]))
        for r in client.get(f"/api/leaves/history/{employee_id}", headers=auth(token)).json()
        if r["status"] in ("pending", "pending_hr", "approved")
    ]
    day = start or date.today() + timedelta(days=365)
    while is_weekend_day(day) or any(s <= day <= e for s, e in taken):
        day += timedelta(days=1)
    return day


def reject_if_pending(client, admin_token: str, leave: dict) -> None:
    """Clean up a leave a test created: rejecting frees its dates for reuse.
    (An approved leave cannot be undone; free_weekday steps around those.)"""
    if not leave:
        return
    # Re-read: the test may have approved or rejected it since it was created.
    history = client.get(f"/api/leaves/history/{leave['employee_id']}", headers=auth(admin_token)).json()
    current = next((r for r in history if r["id"] == leave["id"]), None)
    if current and current["status"] in ("pending", "pending_hr"):
        client.put(f"/api/leaves/{leave['id']}/reject", headers=auth(admin_token))


@pytest.fixture(autouse=True)
def _central_settings_env_only(monkeypatch):
    """Roadmap 57: helpers without a session read .env values here, never the app's own database."""
    from app.services import central_settings
    central_settings.forget()
    monkeypatch.setattr(central_settings, "_open_session", lambda: None)
