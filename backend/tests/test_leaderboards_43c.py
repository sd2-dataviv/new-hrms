"""Roadmap 43 C: the shared measures (leave never lowers one), leaderboards (who is in it, ties, hiding a name,
top N and your own place, snapshots, team boards), the set-up, the feed post, an award from a board, and KPI
updates (history, at risk, no update in 14 days, the weekly job)."""
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.attendance import AttendanceLog
from app.models.feed import Award, FeedPost
from app.models.goal import Goal
from app.models.leaderboard import GoalUpdate, Leaderboard, LeaderboardSnapshot
from app.models.leave import LeaveRequest
from app.models.notification import Notification
from app.models.okr import Objective
from app.models.shopfloor import PieceRate, ProductionEntry
from app.services import kpi_updates, leaderboards as svc
from app.services import perf_measures as pm
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

OCT = (date(2026, 10, 1), date(2026, 10, 31))       # Sundays off (the test shift): 27 working days
TODAY = date.today()
OCT_1 = datetime(2026, 10, 1, 9)


@pytest.fixture(autouse=True)
def _files(tmp_path, monkeypatch):
    from app.routers import documents
    from app.services import feed
    monkeypatch.setattr(feed, "FILES_DIR", str(tmp_path / "feed"))
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


@pytest.fixture
def client(db):
    from app.routers import goals, leaderboards
    api = FastAPI()
    api.include_router(leaderboards.router, prefix="/api")
    api.include_router(goals.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def days(start=OCT[0], end=OCT[1]):
    d = start
    while d <= end:
        if d.weekday() != 6:
            yield d
        d += timedelta(days=1)


def came(db, e, d, hh=10, mm=0):
    db.add(AttendanceLog(employee_id=e.id, date=d, login_time=datetime(d.year, d.month, d.day, hh, mm),
                         logout_time=datetime(d.year, d.month, d.day, 19, 0)))


def person(db, name, role="employee", manager=None, dept="Production", joined=date(2025, 1, 1)):
    e = make_employee(db, name, role=role, manager=manager)
    e.department, e.join_date = dept, datetime.combine(joined, datetime.min.time())
    db.commit()
    return e


@pytest.fixture
def floor(db):
    hr = person(db, "Hema", role="admin", dept="HR")
    boss = person(db, "Boss", role="manager")
    asha = person(db, "Asha", manager=boss)
    bala = person(db, "Bala", manager=boss)
    chitra = person(db, "Chitra", manager=boss)
    esha = person(db, "Esha")
    dev = person(db, "Dev", joined=date(2026, 10, 22))
    for i, d in enumerate(days()):
        came(db, asha, d)
        came(db, bala, d, 11 if i < 9 else 10)                     # late on 9 days
        if not date(2026, 10, 12) <= d <= date(2026, 10, 17):
            came(db, chitra, d)                                     # on leave Mon 12 - Sat 17
        if i >= 7:
            came(db, esha, d)                                       # absent 7 days
        if d >= date(2026, 10, 22):
            came(db, dev, d)
    db.add(LeaveRequest(employee_id=chitra.id, leave_type="casual", start_date=date(2026, 10, 12),
                        end_date=date(2026, 10, 17), days_requested=6, status="approved", reason="x"))
    db.commit()
    return {"hr": hr, "boss": boss, "asha": asha, "bala": bala, "chitra": chitra, "esha": esha, "dev": dev}


def board(db, hr, **kw):
    b = Leaderboard(name=kw.pop("name", "Always On Time"), kind=kw.pop("kind", "people"), period="month",
                    scope=kw.pop("scope", {}),
                    measures=kw.pop("measures", [{"key": "punctuality", "weight": 2}, {"key": "present", "weight": 1}]),
                    visibility=kw.pop("visibility", "members"), top_n=kw.pop("top_n", 3), created_by=hr.id, **kw)
    db.add(b)
    db.commit()
    return b


def test_attendance_measures_leave_never_lowers(db, floor):
    emps = [floor[k] for k in ("asha", "bala", "chitra", "esha", "dev")]
    vals, att = pm.values(db, emps, *OCT, TODAY, ["present", "punctuality"])
    assert att[floor["asha"].id]["working"] == 27 and vals[floor["asha"].id] == {"present": 100.0, "punctuality": 100.0}
    assert vals[floor["bala"].id]["punctuality"] == round(18 / 27 * 100, 1)
    assert vals[floor["chitra"].id] == {"present": 100.0, "punctuality": 100.0}       # 6 leave days not counted
    assert att[floor["chitra"].id]["working"] == 21 and att[floor["chitra"].id]["leave"] == 6
    assert vals[floor["esha"].id]["present"] == round(20 / 27 * 100, 1)
    assert att[floor["dev"].id]["working"] == 9                                        # joined the 22nd


def test_ranks_ties_left_out_and_parts(db, floor):
    b = board(db, floor["hr"])
    data = svc.compute(db, b, *OCT, TODAY)
    by = {r["name"]: r for r in data["rows"]}
    assert "Dev" not in by and data["left_out"] >= 1                                   # 9 working days
    assert by["Asha"]["rank"] == by["Chitra"]["rank"] == 1 and by["Asha"]["score"] == 100.0
    assert by["Esha"]["rank"] == 3 and by["Bala"]["rank"] == 4
    assert by["Bala"]["score"] == round((18 / 27 * 100 * 2 + 100) / 3, 1)
    assert [p["key"] for p in by["Bala"]["parts"]] == ["punctuality", "present"]


def test_members_see_top_n_and_their_place_names_can_hide(db, floor):
    floor["chitra"].board_hidden = True
    db.commit()
    b = board(db, floor["hr"])
    v = svc.board_view(db, floor["bala"], b, "2026-10")
    assert not v["full"] and [r["rank"] for r in v["rows"]] == [1, 1, 3, 4]
    names = [r["name"] for r in v["rows"]]
    assert svc.HIDDEN in names and "Chitra" not in names
    assert all("parts" not in r for r in v["rows"] if not r["me"]) and v["rows"][-1]["parts"]
    assert v["me"]["rank"] == 4 and v["me"]["target_rank"] == 3 and v["me"]["focus"] == "On Time"
    assert v["me"]["points_needed"] > 0
    hr_view = svc.board_view(db, floor["hr"], b, "2026-10")
    assert hr_view["full"] and "Chitra" in [r["name"] for r in hr_view["rows"]]
    assert "Chitra" in [r["name"] for r in svc.board_view(db, floor["boss"], b, "2026-10")["rows"]]   # her manager
    other = person(db, "Ola", dept="Stores")
    b2 = board(db, floor["hr"], name="Stores Only", scope={"departments": ["Stores"]})
    with pytest.raises(Exception) as e:
        svc.board_view(db, floor["bala"], b2, "2026-10")
    assert getattr(e.value, "status_code", None) == 404
    mine = svc.board_view(db, other, b2, "2026-10")                                    # never in: absent, ranked
    assert mine["total"] == 1 and mine["rows"][0]["me"] and mine["me"]["score"] == 0.0
    b3 = board(db, floor["hr"], name="Managers Only", visibility="managers")
    with pytest.raises(Exception):
        svc.board_view(db, floor["bala"], b3, "2026-10")
    assert svc.board_view(db, floor["boss"], b3, "2026-10")["full"]


def test_closed_period_is_a_snapshot(db, floor):
    b = board(db, floor["hr"])
    first = svc.board_view(db, floor["hr"], b, "2026-10")
    assert first["closed"] and db.query(LeaderboardSnapshot).count() == 1
    for d in days():
        db.query(AttendanceLog).filter(AttendanceLog.employee_id == floor["asha"].id, AttendanceLog.date == d) \
            .update({"login_time": datetime(d.year, d.month, d.day, 12, 0)})
    db.commit()
    again = svc.board_view(db, floor["hr"], b, "2026-10")
    assert [(r["name"], r["rank"]) for r in again["rows"]] == [(r["name"], r["rank"]) for r in first["rows"]]


def test_goals_output_counts_and_team_boards(db, floor):
    a, b_ = floor["asha"], floor["bala"]
    db.add_all([Goal(employee_id=a.id, title="Units", category="kpi", target_value=100, current_value=80, weight=2,
                     due_date=date(2026, 10, 31), created_at=OCT_1),
                Goal(employee_id=a.id, title="Audits", category="kpi", target_value=10, current_value=4, weight=1,
                     due_date=date(2026, 10, 31), created_at=OCT_1),
                Goal(employee_id=a.id, title="Old", category="kpi", target_value=10, current_value=0,
                     due_date=date(2026, 8, 31), created_at=OCT_1)])
    o = Objective(title="Ship", owner_id=b_.id, start_date=date(2026, 10, 1), end_date=date(2026, 12, 31),
                  status="active", level="personal")
    db.add(o)
    db.flush()
    db.add(Goal(employee_id=b_.id, objective_id=o.id, title="KR", category="kpi", target_value=10, current_value=5,
                created_at=OCT_1))
    r = PieceRate(code="STITCH", name="Stitching", rate=2.0, target_per_day=100)
    db.add(r)
    db.flush()
    for d in list(days())[:10]:
        db.add(ProductionEntry(employee_id=a.id, date=d, piece_rate_id=r.id, quantity=120, rejected=0, target_per_day=100))
        db.add(ProductionEntry(employee_id=b_.id, date=d, piece_rate_id=r.id, quantity=90, rejected=10, target_per_day=100))
    db.commit()
    vals, _ = pm.values(db, [a, b_], *OCT, TODAY)
    assert vals[a.id]["kpi"] == round((80 * 2 + 40) / 3, 1) and "key_results" not in vals[a.id]
    assert vals[b_.id]["key_results"] == 50.0
    assert vals[a.id]["output"] == 120.0 and vals[a.id]["quality"] == 100.0 and vals[b_.id]["quality"] == 90.0
    assert vals[a.id]["courses"] == 0 and vals[a.id]["awards"] == 0
    stars = board(db, floor["hr"], name="Production Stars", measures=[{"key": "output", "weight": 3}, {"key": "quality", "weight": 1}])
    rows = {x["name"]: x for x in svc.compute(db, stars, *OCT, TODAY)["rows"]}
    assert set(rows) == {"Asha", "Bala"}                                              # no entries: not ranked
    assert rows["Asha"]["score"] == 100.0 and rows["Bala"]["parts"][0]["points"] == 75.0   # 90 of the best 120
    floor["esha"].department = "Packing"
    db.commit()
    teams = board(db, floor["hr"], name="Depts", kind="teams", team_by="department")
    t = {x["name"]: x for x in svc.compute(db, teams, *OCT, TODAY)["rows"]}
    assert {"Production", "Packing"} <= set(t) and t["Packing"]["people"] == 1


def test_goals_as_at_period_end_counts_and_day_rule(db, floor):
    a, b_, c, dev = floor["asha"], floor["bala"], floor["chitra"], floor["dev"]
    ga = Goal(employee_id=a.id, title="Units", category="kpi", target_value=100, current_value=90,
              due_date=date(2026, 11, 30), created_at=datetime(2026, 10, 5, 9))
    gb = Goal(employee_id=b_.id, title="Late", category="kpi", target_value=100, current_value=70,
              due_date=date(2026, 11, 30), created_at=datetime(2026, 11, 10, 9))
    gc = Goal(employee_id=c.id, title="Audits", category="kpi", target_value=100, current_value=50,
              due_date=date(2026, 11, 30), created_at=datetime(2026, 10, 1, 9))
    gd = Goal(employee_id=dev.id, title="Learn", category="kpi", target_value=10, current_value=5,
              due_date=date(2026, 10, 31), created_at=datetime(2026, 10, 22, 9))
    db.add_all([ga, gb, gc, gd])
    db.flush()
    db.add_all([GoalUpdate(goal_id=ga.id, employee_id=a.id, from_value=0, to_value=40, created_at=datetime(2026, 10, 20, 9)),
                GoalUpdate(goal_id=ga.id, employee_id=a.id, from_value=40, to_value=90, created_at=datetime(2026, 11, 15, 9)),
                GoalUpdate(goal_id=gc.id, employee_id=c.id, from_value=10, to_value=50, created_at=datetime(2026, 11, 5, 9))])
    db.commit()
    today = date(2026, 12, 10)
    kpi, _ = pm.goals(db, [a.id, b_.id, c.id, dev.id], *OCT, today)
    assert kpi[a.id] == 40.0 and kpi[c.id] == 10.0 and b_.id not in kpi and kpi[dev.id] == 50.0
    kpi, _ = pm.goals(db, [a.id, b_.id], date(2026, 11, 1), date(2026, 11, 30), today)
    assert kpi[a.id] == 90.0 and kpi[b_.id] == 70.0
    kpi, _ = pm.goals(db, [a.id], *OCT, date(2026, 10, 25))                          # open period: today's value
    assert kpi[a.id] == 90.0
    goals_board = board(db, floor["hr"], name="Goals", measures=[{"key": "kpi", "weight": 1}])
    rows = {x["name"]: x["score"] for x in svc.compute(db, goals_board, *OCT, today)["rows"]}
    assert rows == {"Dev": 50.0, "Asha": 40.0, "Chitra": 10.0}                       # no day rule for goals
    learning = board(db, floor["hr"], name="Learning", measures=[{"key": "courses", "weight": 1}])
    data = svc.compute(db, learning, *OCT, today)
    assert data["rows"] == [] and data["left_out"] == len(svc.members(db, learning))   # all 0: nobody ranked


def test_setup_validation_and_starters(client, db, floor):
    h = auth(floor["hr"])
    assert client.post("/api/leaderboards/starters", headers=h).status_code == 201
    assert len(client.post("/api/leaderboards/starters", headers=h).json()) == 0            # once only
    assert {b["name"] for b in client.get("/api/leaderboards", headers=h).json()} >= {"Production Stars", "Learning Champions"}
    bad = {"name": "X Board", "measures": [{"key": "salary", "weight": 1}]}
    assert client.post("/api/leaderboards", json=bad, headers=h).status_code == 422
    assert client.post("/api/leaderboards", json={**bad, "measures": [{"key": "present", "weight": 0}]}, headers=h).status_code == 422
    assert client.post("/api/leaderboards", json={**bad, "measures": [{"key": "present"}], "top_n": 2}, headers=h).status_code == 422
    ok = client.post("/api/leaderboards", json={"name": "Line A Stars", "measures": [{"key": "present", "weight": 2}],
                                                "scope": {"departments": ["Production"]}, "top_n": 5}, headers=h)
    assert ok.status_code == 201 and ok.json()["scope"] == {"departments": ["Production"]}
    assert client.post("/api/leaderboards/starters", headers=auth(floor["bala"])).status_code == 403
    bid = ok.json()["id"]
    assert client.put(f"/api/leaderboards/{bid}", json={"top_n": 7}, headers=h).json()["top_n"] == 7
    assert client.put(f"/api/leaderboards/{bid}", json={"is_active": False}, headers=h).json()["is_active"] is False
    assert bid not in [b["id"] for b in client.get("/api/leaderboards", headers=auth(floor["asha"])).json()]


def test_post_top_three_and_award_from_board(client, db, floor):
    floor["chitra"].board_hidden = True
    db.commit()
    b = board(db, floor["hr"])
    h = auth(floor["hr"])
    pid = client.post(f"/api/leaderboards/{b.id}/post?period=2026-10", headers=h).json()["post_id"]
    p = db.get(FeedPost, pid)
    assert "Asha" in p.text and svc.HIDDEN in p.text and "Chitra" not in p.text and "Bala" not in p.text
    assert client.post(f"/api/leaderboards/{b.id}/post?period=2026-10", headers=h).json()["post_id"] == pid
    month = TODAY.strftime("%Y-%m")
    assert client.post(f"/api/leaderboards/{b.id}/post?period={month}", headers=h).status_code == 409   # not ended
    r = client.post(f"/api/leaderboards/{b.id}/award", json={"employee_id": floor["asha"].id, "period": "2026-10"}, headers=h)
    assert r.status_code == 201, r.text
    a = db.get(Award, r.json()["award_id"])
    assert a.winner_id == floor["asha"].id and a.status == "decided" and a.period == "2026-10"
    assert client.post(f"/api/leaderboards/{b.id}/award", json={"employee_id": floor["dev"].id, "period": "2026-10"},
                       headers=h).status_code == 422                                     # not ranked


def test_month_end_job(db, floor, monkeypatch):
    b = board(db, floor["hr"], post_to_feed=True)
    monkeypatch.setattr(svc, "today_of", lambda db, v=None: date(2026, 11, 1))
    assert svc.month_end(db) == {"snapshots": 1, "posted": 1}
    assert svc.month_end(db) == {"snapshots": 0, "posted": 0}
    assert db.query(LeaderboardSnapshot).filter_by(leaderboard_id=b.id).one().post_id


def test_my_rank(db, floor, monkeypatch):
    board(db, floor["hr"])
    monkeypatch.setattr(svc, "today_of", lambda db, v=None: date(2026, 10, 31))
    svc.forget()
    mine = svc.my_ranks(db, floor["bala"])
    assert len(mine) == 1 and mine[0]["me"]["rank"] == 4 and mine[0]["period_label"] == "October 2026"
    assert svc.my_ranks(db, floor["dev"])[0]["me"] is None                          # in it, not enough days


def test_kpi_history_at_risk_and_stale(client, db, floor):
    a = floor["asha"]
    g = Goal(employee_id=a.id, title="Defects", category="kpi", target_value=100, current_value=0,
             start_date=TODAY - timedelta(days=30), due_date=TODAY + timedelta(days=30))
    old = Goal(employee_id=floor["bala"].id, title="Audits", category="kpi", target_value=10, current_value=1)
    db.add_all([g, old])
    db.commit()
    old.created_at = old.updated_at = datetime.utcnow() - timedelta(days=20)
    db.commit()
    r = client.patch(f"/api/goals/{g.id}/progress", json={"current_value": 20, "comment": "Line 2 fixed"}, headers=auth(a))
    assert r.status_code == 200, r.text
    u = db.query(GoalUpdate).one()
    assert (u.from_value, u.to_value, u.comment, u.by_id) == (0, 20, "Line 2 fixed", a.id)
    feed = client.get("/api/kpi-updates", headers=auth(floor["boss"])).json()
    assert feed["total"] == 1 and feed["items"][0]["title"] == "Defects" and feed["items"][0]["by_self"]
    assert client.get("/api/kpi-updates", headers=auth(floor["esha"])).json()["total"] == 0    # not hers
    hl = client.get("/api/kpi-updates/health", headers=auth(floor["hr"])).json()
    assert [x["title"] for x in hl["at_risk"]] == ["Defects"]                        # 20 % done, half the time gone
    assert [x["title"] for x in hl["stale"]] == ["Audits"]
    out = kpi_updates.weekly(db, TODAY)
    assert out["reminded"] == 1 and out["summaries"] == 1
    assert db.query(Notification).filter_by(employee_id=floor["bala"].id, title="Time to update your goals").count() == 1


def test_checkin_keeps_key_result_history(db, floor):
    from app.services import okr
    b_ = floor["bala"]
    o = Objective(title="Ship", owner_id=b_.id, start_date=TODAY - timedelta(days=10), end_date=TODAY + timedelta(days=50),
                  status="active", level="personal")
    db.add(o)
    db.flush()
    kr = Goal(employee_id=b_.id, objective_id=o.id, title="KR", category="kpi", target_value=10, current_value=2)
    db.add(kr)
    db.commit()
    okr.checkin(db, b_, o, [{"goal_id": kr.id, "current_value": 6}], "on_track", "Good week")
    u = db.query(GoalUpdate).one()
    assert (u.goal_id, u.from_value, u.to_value, u.source, u.comment) == (kr.id, 2, 6, "checkin", "Good week")
