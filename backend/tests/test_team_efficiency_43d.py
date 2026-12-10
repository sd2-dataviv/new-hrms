"""Roadmap 43 D: team efficiency. Measures side by side for departments, sites, lines and managers' teams (leave
never counts against a team), who sees which team, targets, the nightly snapshots (past months stay as they were),
the alert after two months below target, the 6-month lines, Excel and the Team metrics dataset."""
import io
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.attendance import AttendanceLog
from app.models.leaderboard import TeamMetricSnapshot
from app.models.leave import LeaveRequest
from app.models.notification import Notification
from app.models.org import OvertimeApproval
from app.models.task import Task
from app.services import report_builder as rb
from app.services import team_efficiency as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

OCT, SEP = (date(2026, 10, 1), date(2026, 10, 31)), (date(2026, 9, 1), date(2026, 9, 30))
TODAY = date.today()


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


@pytest.fixture
def client(db):
    from app.routers import team_efficiency
    api = FastAPI()
    api.include_router(team_efficiency.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def workdays(start, end):
    d = start
    while d <= end:
        if d.weekday() != 6:
            yield d
        d += timedelta(days=1)


def came(db, e, d, hh=10):
    db.add(AttendanceLog(employee_id=e.id, date=d, login_time=datetime(d.year, d.month, d.day, hh, 0),
                         logout_time=datetime(d.year, d.month, d.day, 19, 0)))


def person(db, name, role="employee", manager=None, dept="Production"):
    e = make_employee(db, name, role=role, manager=manager)
    e.department, e.join_date = dept, datetime(2025, 1, 1)
    db.commit()
    return e


@pytest.fixture
def org(db):
    hr = person(db, "Hema", role="admin", dept="HR")
    head = person(db, "Head", role="manager", dept="Production")
    boss = person(db, "Boss", role="manager", manager=head)
    ravi = person(db, "Ravi", manager=boss)
    sita = person(db, "Sita", manager=boss)
    amir = person(db, "Amir", manager=head, dept="Stores")
    for e in (head, boss, ravi, sita, amir, hr):
        for i, d in enumerate(workdays(*SEP)):
            came(db, e, d)
        for i, d in enumerate(workdays(*OCT)):
            if e is sita and date(2026, 10, 12) <= d <= date(2026, 10, 17):
                continue                                   # on leave
            if e is ravi and i < 3:
                continue                                   # absent 3 days
            came(db, e, d, 11 if (e is ravi and i < 10) else 10)
    db.add(LeaveRequest(employee_id=sita.id, leave_type="casual", start_date=date(2026, 10, 12), end_date=date(2026, 10, 17),
                        days_requested=6, status="approved", reason="x"))
    db.add(OvertimeApproval(employee_id=ravi.id, date=date(2026, 10, 5), hours=4, status="approved",
                            created_at=datetime(2026, 10, 5, 9), decided_at=datetime(2026, 10, 5, 21)))
    db.add(OvertimeApproval(employee_id=sita.id, date=date(2026, 10, 6), hours=2, status="pending"))
    db.add(Task(employee_id=ravi.id, title="Fix", status="completed", due_date=date(2026, 10, 10),
                completed_at=datetime(2026, 10, 9, 12)))
    db.add(Task(employee_id=sita.id, title="Late one", status="completed", due_date=date(2026, 10, 10),
                completed_at=datetime(2026, 10, 12, 12)))
    db.commit()
    return {"hr": hr, "head": head, "boss": boss, "ravi": ravi, "sita": sita, "amir": amir}


def test_measures_side_by_side_leave_not_counted(db, org):
    emps = [org["ravi"], org["sita"]]
    m = svc.measure(db, emps, *OCT, TODAY, kind="manager", key=str(org["boss"].id))
    assert m["headcount"] == 2
    assert m["present_pct"] == round((24 + 21) / (27 + 21) * 100, 1)        # Sita's 6 leave days left out
    assert m["absent_pct"] == round(3 / 48 * 100, 1)
    assert m["late_pct"] == round(7 / 45 * 100, 1)                          # Ravi late on 7 of the days he came
    assert m["ot_hours_per_head"] == 2.0 and m["ot_pending"] == 1
    assert m["tasks_on_time_pct"] == 50.0 and m["decide_hours"] == 12.0
    assert "output_pct" not in m and "active_pct" not in m                  # no data / not switched on
    assert m["hours_per_day"] == round((7 * 8 + 17 * 9 + 21 * 9) / 45, 1)     # late days start an hour later


def test_who_sees_which_team(client, db, org):
    h = client.get("/api/team-efficiency?kind=department&period=month&ref=2026-10-01", headers=auth(org["hr"])).json()
    assert {t["name"] for t in h["teams"]} >= {"Production", "Stores"} and h["company"]["headcount"] == 6
    assert h["closed"] and h["label"] == "October 2026" and h["previous_label"] == "September 2026"
    prod = next(t for t in h["teams"] if t["name"] == "Production")
    assert prod["before"]["present_pct"] == 100.0 and prod["values"]["present_pct"] < 100
    head = client.get("/api/team-efficiency?kind=department&ref=2026-10-01", headers=auth(org["head"])).json()
    assert head["kind"] == "manager" and [t["key"] for t in head["teams"]] == [str(org["head"].id), str(org["boss"].id)]
    assert head["company"] is None
    boss = client.get("/api/team-efficiency?ref=2026-10-01", headers=auth(org["boss"])).json()
    assert [t["key"] for t in boss["teams"]] == [str(org["boss"].id)]
    assert client.get(f"/api/team-efficiency/people?kind=manager&key={org['head'].id}", headers=auth(org["boss"])).status_code == 404
    assert client.get("/api/team-efficiency", headers=auth(org["ravi"])).status_code == 403
    p = client.get(f"/api/team-efficiency/people?kind=manager&key={org['boss'].id}&ref=2026-10-01", headers=auth(org["head"])).json()
    assert {r["name"] for r in p["rows"]} == {"Ravi", "Sita"}


def test_targets_snapshots_and_alerts(client, db, org, monkeypatch):
    h = auth(org["hr"])
    assert client.put("/api/team-efficiency/settings", json={"targets": {"present_pct": 101}}, headers=h).status_code == 422
    assert client.put("/api/team-efficiency/settings", json={"targets": {"headcount": 5}}, headers=h).status_code == 422
    assert client.put("/api/team-efficiency/settings", json={"targets": {"present_pct": 99}}, headers=auth(org["boss"])).status_code == 403
    s = client.put("/api/team-efficiency/settings", json={"targets": {"present_pct": 99, "late_pct": 5}}, headers=h).json()
    assert s["targets"] == {"present_pct": 99.0, "late_pct": 5.0} and s["desktop"] is False
    svc.store_month(db, SEP[0], TODAY)
    svc.store_month(db, OCT[0], TODAY)
    row = db.query(TeamMetricSnapshot).filter_by(kind="manager", key=str(org["boss"].id), month=OCT[0], measure="present_pct").one()
    assert row.below and row.target == 99.0 and row.people == 2
    assert svc.alerts(db, OCT[0]) == 0                                       # September was fine
    db.query(TeamMetricSnapshot).filter_by(kind="manager", key=str(org["boss"].id), month=SEP[0], measure="late_pct").update({"below": True})
    db.query(TeamMetricSnapshot).filter_by(kind="manager", key=str(org["boss"].id), month=OCT[0], measure="late_pct").update({"below": True})
    db.commit()
    assert svc.alerts(db, OCT[0]) >= 1
    told = db.query(Notification).filter(Notification.title.like("Below target two months running%"))
    assert {n.employee_id for n in told} >= {org["hr"].id, org["boss"].id}
    # a closed month comes from its snapshot: a later correction does not change it
    db.query(TeamMetricSnapshot).filter_by(kind="manager", key=str(org["boss"].id), month=OCT[0], measure="present_pct").update({"value": 12.5})
    db.commit()
    o = client.get("/api/team-efficiency?kind=manager&ref=2026-10-01", headers=h).json()
    assert next(t for t in o["teams"] if t["key"] == str(org["boss"].id))["values"]["present_pct"] == 12.5


def test_trend_excel_and_dataset(client, db, org, monkeypatch):
    monkeypatch.setattr(svc, "today_of", lambda db, v=None: date(2026, 11, 5))
    svc.store_month(db, SEP[0], date(2026, 11, 5))
    t = client.get(f"/api/team-efficiency/trend?kind=manager&key={org['boss'].id}", headers=auth(org["hr"])).json()
    assert t["months"] == ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
    assert t["series"]["present_pct"][3] == 100.0 and t["series"]["present_pct"][4] < 100
    assert t["series"]["present_pct"][:3] == [None, None, None]              # before any attendance: no data, not absent
    r = client.get("/api/team-efficiency.xlsx?kind=department&ref=2026-10-01", headers=auth(org["hr"]))
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    text = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert "Production" in text and "Company" in text and "Present (%)" in text
    res = rb.execute(db, org["hr"], {"dataset": "team_metrics", "fields": ["team_kind", "team", "month", "measure", "value"],
                                     "filters": [{"field": "measure", "op": "in", "value": ["Present"]}]},
                     today=date(2026, 11, 5))
    rows = {(r[0], r[1]): r[4] for r in res.rows}
    assert rows[("Manager's Team", "Boss")] == 100.0 and rows[("Department", "Production")] == 100.0


def test_desktop_activity_only_when_on(db, org):
    db.query(AttendanceLog).filter(AttendanceLog.employee_id == org["ravi"].id).update({"active_minutes": 300, "idle_minutes": 100})
    db.commit()
    assert "active_pct" not in svc.overview(db, org["hr"], "manager", "month", "2026-10-01")["teams"][0]["values"]
    svc.save_settings(db, org["hr"], {"targets": {}, "desktop": True})
    team = next(t for t in svc.overview(db, org["hr"], "manager", "month", "2026-10-01")["teams"] if t["key"] == str(org["boss"].id))
    assert team["values"]["active_pct"] == 75.0
