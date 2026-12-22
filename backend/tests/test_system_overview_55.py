"""Roadmap 55 (D): the root's Overview: the install's health, each company's state, what needs attention.

    pytest tests/test_system_overview_55.py -v
"""
import json
from datetime import date, timedelta

import pytest

from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.org import HRScope
from app.services import location_service, monitoring, system_overview as so
from test_company_kind_50e import company, env, fresh, person, site  # noqa: F401  (fixtures)
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit

GOOD = {"status": "ok", "db": "ok", "scheduler": {"status": "ok"}, "disk": {"status": "ok", "free_pct": 90},
        "face_model": {"configured": True, "reachable": True}, "backup": {"status": "ok"},
        "encryption": {"status": "ok"}, "malware_scan": {"enabled": True, "state": "up"},
        "alerts": {"email": True}, "counts": {"server_errors_24h": 0, "jobs_failing": 0}}


@pytest.fixture
def healthy(monkeypatch):
    monkeypatch.setattr(monitoring, "details", lambda db: dict(GOOD))


def codes(items):
    return [i["code"] for i in items]


def test_install_issues_follow_the_health_answer():
    assert so.install_issues(GOOD) == []
    bad = {**GOOD, "db": "error", "disk": {"status": "low", "free_pct": 4}, "face_model": {"configured": True, "reachable": False},
           "backup": {"status": "not_set_up"}, "malware_scan": {"enabled": True, "state": "down"}, "alerts": {"email": False},
           "counts": {"server_errors_24h": 3, "jobs_failing": 1}}
    got = so._sorted(so.install_issues(bad))
    assert codes(got) == ["db_down", "disk_low", "face_down", "backup_none", "scan_down", "server_errors",
                          "jobs_failing", "alerts_off"]
    assert "4% free" in got[1]["text"] and got[0]["company_id"] is None and got[0]["level"] == "high"


def test_a_company_from_not_set_up_to_good(db, env, healthy):  # noqa: F811
    c = env["c"]
    co = company(db, "Shreeji", default=True)
    pune = site(db, co, "Pune")
    r = c.get("/api/system/overview")
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["companies"] if x["id"] == co.id)
    assert row["status"] == "not_set_up" and codes(row["issues"]) == ["no_admin", "setup_unfinished", "no_people", "checklist_open"]
    assert r.json()["issues"][0]["code"] == "no_admin" and r.json()["issues"][0]["tab"] == "admins"

    hr = person(db, "Asha Admin", pune, role="admin")
    db.add(HRScope(employee_id=hr.id, entity_id=co.id))
    worker = person(db, "Ravi Kumar", pune)
    co.rules = {**(co.rules or {}), "setup_done": True}
    db.commit()
    row = next(x for x in c.get("/api/system/overview").json()["companies"] if x["id"] == co.id)
    assert row["people"] == 1 and row["sites"] == 2 and row["admins"]["total"] == 1      # Pune + the default Head Office
    assert "no_punches" in codes(row["issues"]) and "no_two_step" in codes(row["issues"])
    assert row["status"] == "good"                       # only low ones left: setup done, someone in charge

    log = AttendanceLog(employee_id=worker.id, date=date.today())
    db.add(log)
    db.flush()
    at = location_service.now_in("Asia/Kolkata") - timedelta(hours=2)   # punches are in the site's wall-clock time
    db.add(AttendancePunch(employee_id=worker.id, log_id=log.id, punched_at=at,
                           kind="in", source="face", location_id=pune.id))
    db.commit()
    body = c.get("/api/system/overview").json()
    row = next(x for x in body["companies"] if x["id"] == co.id)
    assert row["punches_24h"] == 1 and "no_punches" not in codes(row["issues"])
    assert row["last_punch_at"] == (at - timedelta(hours=5, minutes=30)).isoformat() + "Z"     # sent as UTC
    text = json.dumps(body)
    assert "Ravi" not in text and "Asha" not in text and "@" not in json.dumps(body["companies"])   # counts only


def test_an_off_company_has_no_issues_and_only_the_root_sees_it(db, env, healthy):  # noqa: F811
    from app.core.dependencies import get_current_user
    from app.services import system_root
    co = company(db, "Closed Co", active=False)
    row = next(x for x in env["c"].get("/api/system/overview").json()["companies"] if x["id"] == co.id)
    assert row["status"] == "off" and row["issues"] == []
    env["api"].dependency_overrides.pop(system_root.current)
    env["who"]["user"] = person(db, "Hr Meera", role="admin")
    assert env["api"].dependency_overrides[get_current_user]() is not None
    assert env["c"].get("/api/system/overview").status_code in (401, 403)
