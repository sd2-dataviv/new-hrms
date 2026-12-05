"""Stage 4: one scheduler, job monitoring, and the production settings guard (unit, in-process).

- RUN_SCHEDULER=false starts nothing;
- the scheduler lock lets only one process run the jobs; another stands by and takes over
  when the holder's lock is gone (simulated with fake lock functions);
- every job is wrapped: job_started / job_finished(ok=...) reach services/monitoring.py, a
  failing job reports ok=False, and a missing monitoring module is not an error;
- APP_ENV=production refuses demo data, open sign-up, a weak database password and a CORS wildcard.
"""
import os
import sys
import types

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

from apscheduler.schedulers.background import BackgroundScheduler  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app import scheduler as S  # noqa: E402
from app.core import config  # noqa: E402

pytestmark = pytest.mark.unit

STRONG_KEY = "k" * 48
STRONG_DB = "postgresql://hr_user:Zq8vR2mT6pLx9wKc4nHs@db:5432/hr_manager"


class FakeLock:
    def __init__(self):
        self.ok = True
        self.released = False

    def alive(self):
        return self.ok

    def release(self):
        self.released = True


@pytest.fixture
def sched(monkeypatch):
    """A fresh scheduler and lock state for each test (one simulated process)."""
    fresh = BackgroundScheduler(timezone="Asia/Kolkata")
    monkeypatch.setattr(S, "scheduler", fresh)
    monkeypatch.setattr(S, "_lock", None)
    monkeypatch.setattr(S, "_try_lock", None)
    monkeypatch.setattr(S.settings, "RUN_SCHEDULER", True)
    yield fresh
    if fresh.running:
        fresh.shutdown(wait=False)


def _job_ids(sched):
    return {j.id for j in sched.get_jobs()}


def test_run_scheduler_false_starts_nothing(sched, monkeypatch):
    monkeypatch.setattr(S.settings, "RUN_SCHEDULER", False)
    calls = []
    assert S.start_scheduler(try_lock=lambda: calls.append(1) or FakeLock()) is False
    assert calls == []                     # did not even try the lock
    assert not sched.running
    assert sched.get_jobs() == []


def test_the_lock_holder_runs_the_jobs(sched):
    lock = FakeLock()
    assert S.start_scheduler(try_lock=lambda: lock) is True
    ids = _job_ids(sched)
    assert {S.LEADER_JOB_ID, "daily_hr_alerts", "device_health", "photo_retention", "approval_sla"} <= ids
    assert S.runs_jobs()
    S.stop_scheduler()
    assert lock.released                   # another process can take over at once


def test_a_second_process_does_not_start_the_jobs(sched):
    """The lock is held by another process: only the standby job, no business job."""
    assert S.start_scheduler(try_lock=lambda: None) is False
    assert sched.running
    assert _job_ids(sched) == {S.LEADER_JOB_ID}
    assert not S.runs_jobs()


def test_two_processes_share_one_lock(sched, monkeypatch):
    """Process A takes the lock; process B (a fresh scheduler) sees it taken and runs nothing."""
    held = {"by": None}

    def try_lock_for(name):
        def take():
            if held["by"] in (None, name):
                held["by"] = name
                return FakeLock()
            return None
        return take

    assert S.start_scheduler(try_lock=try_lock_for("A")) is True
    a_jobs = _job_ids(sched)
    sched.shutdown(wait=False)

    # process B: its own scheduler and module state
    b = BackgroundScheduler(timezone="Asia/Kolkata")
    monkeypatch.setattr(S, "scheduler", b)
    monkeypatch.setattr(S, "_lock", None)
    try:
        assert S.start_scheduler(try_lock=try_lock_for("B")) is False
        assert _job_ids(b) == {S.LEADER_JOB_ID}
        assert len(a_jobs) > 5
    finally:
        b.shutdown(wait=False)


def test_standby_takes_over_and_gives_up_when_the_lock_is_lost(sched):
    state = {"lock": None}
    S.start_scheduler(try_lock=lambda: state["lock"])
    assert _job_ids(sched) == {S.LEADER_JOB_ID}

    state["lock"] = FakeLock()             # the holder stopped: the next minute's tick takes over
    S._leader_tick()
    assert "device_health" in _job_ids(sched)

    held = state["lock"]
    held.ok = False                         # its database connection died: the lock is gone
    state["lock"] = None                    # ... and someone else has it now
    S._leader_tick()
    assert _job_ids(sched) == {S.LEADER_JOB_ID}
    assert held.released


def test_a_database_error_while_checking_the_lock_is_not_fatal(sched):
    def boom():
        raise OSError("database unreachable")
    assert S.start_scheduler(try_lock=boom) is False
    assert _job_ids(sched) == {S.LEADER_JOB_ID}


def test_sqlite_needs_no_lock(monkeypatch):
    monkeypatch.setattr(S.settings, "DATABASE_URL", "sqlite://")
    lock = S._take_db_lock()
    assert isinstance(lock, S._NoLock) and lock.alive()


# ── monitoring ────────────────────────────────────────────────────────────────
@pytest.fixture
def fake_monitoring(monkeypatch):
    calls = []
    mod = types.ModuleType("app.services.monitoring")
    mod.job_started = lambda name: calls.append(("started", name))
    mod.job_finished = lambda name, ok, error=None: calls.append(("finished", name, ok, error))
    monkeypatch.setitem(sys.modules, "app.services.monitoring", mod)
    return calls


def test_a_failing_job_reports_job_finished_not_ok(fake_monitoring):
    def broken():
        raise ValueError("payroll exploded")
    assert S._monitored("payroll_auto_run", broken)() is None     # reported, not raised
    assert fake_monitoring[0] == ("started", "payroll_auto_run")
    name, ok, error = fake_monitoring[1][1:]
    assert (name, ok) == ("payroll_auto_run", False)
    assert "ValueError" in error and "payroll exploded" in error


def test_a_job_with_a_failing_part_still_fails(fake_monitoring):
    def two_parts():
        S._raise_if(["retention: disk full"])
    S._monitored("photo_retention", two_parts)()
    assert fake_monitoring[-1][:3] == ("finished", "photo_retention", False)


def test_a_good_job_reports_ok(fake_monitoring):
    assert S._monitored("exits", lambda: 7)() == 7
    assert fake_monitoring == [("started", "exits"), ("finished", "exits", True, None)]


def test_monitoring_that_raises_never_stops_the_job(monkeypatch):
    mod = types.ModuleType("app.services.monitoring")
    mod.job_started = mod.job_finished = lambda *a, **k: 1 / 0
    monkeypatch.setitem(sys.modules, "app.services.monitoring", mod)
    assert S._monitored("exits", lambda: "done")() == "done"


def test_no_monitoring_module_is_fine(monkeypatch):
    monkeypatch.setitem(sys.modules, "app.services.monitoring", None)   # import raises ImportError
    assert S._monitored("exits", lambda: "done")() == "done"


def test_every_scheduled_job_is_monitored(sched):
    S.start_scheduler(try_lock=FakeLock)
    for job in sched.get_jobs():
        if job.id != S.LEADER_JOB_ID:
            assert hasattr(job.func, "__wrapped__"), job.id


# ── APP_ENV=production guard ──────────────────────────────────────────────────
def _prod(**over):
    values = dict(_env_file=None, DATABASE_URL=STRONG_DB, SECRET_KEY=STRONG_KEY, APP_ENV="production",
                  DEMO_MODE=False, ALLOW_SIGNUP=False)
    values.update(over)
    return config.Settings(**values)


def test_production_with_safe_settings_starts():
    s = _prod()
    assert s.is_production
    _prod(ALLOW_SIGNUP=True, ALLOW_SIGNUP_IN_PRODUCTION=True)                 # on purpose
    _prod(CORS_ORIGIN_REGEX=r"https://hrms\.example\.com")


@pytest.mark.parametrize("over, why", [
    ({"DEMO_MODE": True}, "DEMO_MODE"),
    ({"ALLOW_SIGNUP": True}, "ALLOW_SIGNUP"),
    ({"DATABASE_URL": "postgresql://hr_user:hr_password@db:5432/hr_manager"}, "database password"),
    ({"DATABASE_URL": "postgresql://hr_user:short@db:5432/hr_manager"}, "database password"),
    ({"DATABASE_URL": "postgresql://hr_user@db:5432/hr_manager"}, "database password"),
    ({"CORS_ORIGIN_REGEX": ".*"}, "CORS_ORIGIN_REGEX"),
    ({"CORS_ORIGIN_REGEX": r"https?://.*"}, "CORS_ORIGIN_REGEX"),
    ({"CORS_ORIGIN_REGEX": "("}, "CORS_ORIGIN_REGEX"),
])
def test_production_refuses_unsafe_settings(over, why):
    with pytest.raises(ValidationError, match=why):
        _prod(**over)


def test_dev_keeps_the_test_stack_settings():
    config.Settings(_env_file=None, DATABASE_URL="postgresql://hr_user:hr_password@db:5432/hr_manager",
                    SECRET_KEY="unit-test", DEMO_MODE=True, ALLOW_SIGNUP=True, CORS_ORIGIN_REGEX=".*")


def test_app_env_must_be_known():
    with pytest.raises(ValidationError, match="APP_ENV"):
        _prod(APP_ENV="prod")


def test_production_still_needs_a_strong_secret_key():
    with pytest.raises(ValidationError, match="SECRET_KEY is too weak"):
        _prod(SECRET_KEY="unit-test")
