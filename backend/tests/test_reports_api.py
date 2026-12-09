"""Phase 5 C over HTTP: scheduled timesheet reports and broadcasts.

    HR_API_URL=http://localhost:8031 pytest tests/test_reports_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_reports_api.py

The test stack has no SMTP settings, so a report "sent now" is made and kept
as not_emailed, to download.
"""
from datetime import date, timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook

from conftest import auth, unique_name


@pytest.fixture
def schedule(client, admin_token):
    r = client.post("/api/reports/schedules", headers=auth(admin_token), json={
        "name": unique_name("Weekly timesheet"), "frequency": "weekly", "send_time": "08:30",
        "recipients": ["admin@company.com", " alice@company.com "]})
    assert r.status_code == 201, r.text
    yield r.json()
    client.delete(f"/api/reports/schedules/{r.json()['id']}", headers=auth(admin_token))


def _send_now_and_download(client, admin_token, schedule):
    assert schedule["recipients"] == ["admin@company.com", "alice@company.com"]
    r = client.post(f"/api/reports/schedules/{schedule['id']}/run", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "not_emailed" and "SMTP" in run["error"]
    monday = date.fromisoformat(run["start"])
    assert monday.weekday() == 0 and date.fromisoformat(run["end"]) == monday + timedelta(days=6)
    assert any(x["id"] == run["id"] for x in client.get("/api/reports/runs", headers=auth(admin_token)).json())
    f = client.get(f"/api/reports/runs/{run['id']}/download", headers=auth(admin_token))
    assert f.status_code == 200 and run["filename"] in f.headers["content-disposition"]
    assert load_workbook(BytesIO(f.content)).sheetnames == ["Summary", "Daily", "Exceptions"]


def test_send_now_keeps_the_report_to_download(client, admin_token, schedule):
    _send_now_and_download(client, admin_token, schedule)


@pytest.mark.hr_only
def test_reports_in_the_hr_only_portal(client, admin_token, schedule):
    _send_now_and_download(client, admin_token, schedule)


def test_download_any_range_and_scope(client, admin_token):
    today = date.today()
    locs = client.get("/api/locations", headers=auth(admin_token)).json()
    head = next(l for l in locs if l["is_default"])
    r = client.get(f"/api/reports/timesheet.xlsx?start={today - timedelta(days=6)}&end={today}"
                   f"&scope=location&scope_id={head['id']}", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    ws = load_workbook(BytesIO(r.content))["Summary"]
    assert f"Site: {head['name']}" in ws["A1"].value
    too_long = client.get(f"/api/reports/timesheet.xlsx?start={today - timedelta(days=200)}&end={today}",
                          headers=auth(admin_token))
    assert too_long.status_code == 400 and "93 days" in too_long.json()["detail"]
    assert client.get(f"/api/reports/timesheet.xlsx?start={today}&end={today}&scope=agency",
                      headers=auth(admin_token)).status_code == 400


def test_schedules_are_validated_and_hr_only(client, admin_token, alice_token):
    bad = client.post("/api/reports/schedules", headers=auth(admin_token),
                      json={"name": "x" * 3, "frequency": "daily", "recipients": ["not-an-email"]})
    assert bad.status_code == 422
    assert client.post("/api/reports/schedules", headers=auth(admin_token),
                       json={"name": "Dept", "frequency": "daily", "scope": "department"}).status_code == 400
    outside = client.post("/api/reports/schedules", headers=auth(admin_token),
                          json={"name": "Outside", "frequency": "daily", "recipients": ["someone@gmail.com"]})
    assert outside.status_code == 422 and "someone@gmail.com" in outside.text
    assert client.get("/api/reports/schedules", headers=auth(alice_token)).status_code == 403
    assert client.get("/api/reports/runs", headers=auth(alice_token)).status_code == 403


def test_pause_a_schedule(client, admin_token, schedule):
    r = client.put(f"/api/reports/schedules/{schedule['id']}", headers=auth(admin_token), json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False


def test_broadcast_to_one_site(client, admin_token):
    r = client.post("/api/locations", headers=auth(admin_token), json={"name": unique_name("Bcast Site"),
                                                                       "timezone": "Asia/Kolkata"})
    assert r.status_code == 201, r.text
    site = r.json()
    try:
        sent = client.post("/api/notifications", headers=auth(admin_token),
                           json={"title": "Site closed Friday", "location_id": site["id"], "email_copy": True})
        assert sent.status_code == 201 and sent.json() == {"sent": 0, "emailed": 0}    # nobody works there yet
    finally:
        client.put(f"/api/locations/{site['id']}", headers=auth(admin_token), json={"is_active": False})
