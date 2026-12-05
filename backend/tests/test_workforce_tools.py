"""AI-2 MCP tools (app/mcp/workforce_tools.py): the right API call with the caller's token, slim answers."""
import asyncio
from datetime import datetime, timedelta

import pytest

from app.mcp import workforce_tools as w
from app.mcp.policy import policy_of

pytestmark = pytest.mark.unit


@pytest.fixture
def api(monkeypatch):
    calls, answers = [], {}

    async def fake(ctx, method, path, **kw):
        calls.append((method, path, kw))
        return answers.get(path, {})
    monkeypatch.setattr(w, "_call", fake)
    return calls, answers


def run(coro):
    return asyncio.run(coro)


def test_reads_call_the_matching_pages(api):
    calls, _ = api
    run(w.get_camera_log(None, date="2026-11-24", employee_id=7))
    run(w.list_shifts(None))
    run(w.get_shift_roster(None, start="2026-11-23"))
    run(w.get_employee_shift(5, None, date="2026-11-24"))
    run(w.get_timesheet_status(2026, 11, None))
    run(w.list_corrections(None, scope="team"))
    run(w.get_timeguard_exceptions(None, status="all"))
    run(w.get_model_link_status(None))
    assert [(m, p) for m, p, _ in calls] == [
        ("GET", "/attendance/camera-log"), ("GET", "/shifts"), ("GET", "/shifts/roster"),
        ("GET", "/shifts/employee/5"), ("GET", "/timesheets"), ("GET", "/attendance/corrections"),
        ("GET", "/timeguard/exceptions"), ("GET", "/face/link")]
    assert calls[0][2]["params"] == {"date": "2026-11-24", "employee_id": 7}
    assert calls[5][2]["params"] == {"scope": "team", "status": "pending"}


def test_changes_post_their_body(api):
    calls, _ = api
    r = run(w.assign_shift([1, 2], 3, "2026-11-25", None))
    run(w.request_correction("2026-11-23", "forgot to punch out", None, logout_time="19:05"))
    run(w.approve_correction(9, None, note="ok"))
    run(w.reject_correction(10, None))
    assert r["status"] == "SUCCESS" and r["status_code"] == 201
    assert calls[0][:2] == ("POST", "/shifts/assign")
    assert calls[0][2]["json"] == {"employee_ids": [1, 2], "shift_id": 3, "start_date": "2026-11-25", "end_date": None}
    assert calls[1][2]["json"]["logout_time"] == "19:05"
    assert [c[1] for c in calls[2:]] == ["/attendance/corrections/9/approve", "/attendance/corrections/10/reject"]


def test_changes_need_approval_reads_do_not():
    for name in ("assign_shift", "request_correction", "approve_correction", "reject_correction"):
        assert policy_of(name) == "write"
    for name in ("get_camera_log", "get_recent_punches", "list_cameras_status", "get_timeguard_exceptions"):
        assert policy_of(name) == "read"


def test_recent_punches_keep_only_the_window(api, monkeypatch):
    _, answers = api
    now = datetime(2026, 11, 24, 12, 0, tzinfo=w.IST)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now
    monkeypatch.setattr(w, "datetime", Clock)
    t = lambda m: (now - timedelta(minutes=m)).strftime("%H:%M:%S")  # noqa: E731
    answers["/attendance/camera-log"] = {"rows": [
        {"name": "Sahil", "sightings": [{"time": t(10), "outcome": "check_in", "device": {"name": "Check In"}},
                                         {"time": t(5), "outcome": "seen"}]},
        {"name": "Ansh", "sightings": [{"time": t(90), "outcome": "check_in"},
                                        {"time": t(2), "outcome": "check_out", "device": None}]}]}
    r = run(w.get_recent_punches(None, minutes=30))
    assert [(x["name"], x["punch"]) for x in r["data"]] == [("Ansh", "check_out"), ("Sahil", "check_in")]
    assert r["data"][1]["device"] == "Check In"


def test_cameras_are_slimmed_and_errors_are_answers(api, monkeypatch):
    _, answers = api
    answers["/devices/cameras"] = [{"id": 1, "name": "Check In", "location": "Office", "direction_label": "Entry",
                                    "status": {"label": "Connected", "text": "ok"}, "today": 4,
                                    "rtsp_url": "rtsp://user:secret@cam"}]
    r = run(w.list_cameras_status(None))
    assert r["data"] == [{"id": 1, "name": "Check In", "site": "Office", "direction": "Entry",
                          "status": "Connected", "why": "ok", "today": 4}]
    assert "secret" not in str(r)

    async def boom(*a, **k):
        raise RuntimeError("HR API down")
    monkeypatch.setattr(w, "_call", boom)
    r = run(w.list_shifts(None))
    assert r["status"] == "ERROR" and "HR API down" in r["message"]


def test_the_routing_score_by_words_stays_high():
    import io
    from app.ai import eval_routing
    res = eval_routing.run(use_meaning=False, out=io.StringIO())
    assert res["words"]["score"] >= 90, res["words"]["misses"]


def test_shifts_are_slimmed_active_only(api):
    _, answers = api
    answers["/shifts"] = [{"id": 1, "name": "General", "start": "10:00", "end": "19:00", "grace_minutes": 30,
                           "weekly_offs": [6], "is_default": True, "is_active": True, "employee_count": 28,
                           "lunch_start": "12:00"},
                          {"id": 2, "name": "Old", "start": "06:00", "end": "14:00", "is_active": False}]
    r = run(w.list_shifts(None))
    assert r["data"] == [{"id": 1, "name": "General", "time": "10:00-19:00", "grace_min": 30, "off": ["Sun"],
                          "default": True, "people": 28}]


def test_find_a_person_by_name_slim(monkeypatch):
    from app.mcp import employees_tools as et
    people = [{"id": 2, "name": "Alice Smith", "email": "alice@company.com", "department": "Engineering",
               "monthly_salary": 90000, "role": "employee"},
              {"id": 3, "name": "Bob Martinez", "email": "bob@company.com", "department": "Design", "role": "employee"}]

    async def fake(token, include_inactive=False):
        return people
    monkeypatch.setattr(et.client, "list_employees", fake)
    monkeypatch.setattr(et, "_get_access_token", lambda ctx: "t")
    r = run(et.list_employees(None, search="alice"))
    assert [e["id"] for e in r["data"]] == [2] and "monthly_salary" not in r["data"][0]
    assert r["message"] == "1 of 2 employee(s)"
    assert len(run(et.list_employees(None))["data"]) == 2
