"""§74 (§66 phase 8): staff movement (it balances per department and in total, leavers in the period of their last
day, transfers, joiners, rehires, promotions), headcount and people on a past date, the HR scope, the files.

    pytest tests/test_workforce_reports.py -v
"""
import random
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.department import Department
from app.models.employee import Employee
from app.models.job import JobChange
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.models.workforce import EmploymentEvent
from app.services import employment_history as eh
from app.services import location_service, org_scope
from app.services import workforce_reports as wr
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
F, T = date(2026, 3, 1), date(2026, 3, 31)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(timezone.utc))


def person(db, name):
    db.info[eh.OFF] = True                          # the events below are written by hand
    e = Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x")
    db.add(e)
    db.commit()
    db.info.pop(eh.OFF)
    return e


def ev(db, e, day, **after):
    db.add(EmploymentEvent(employee_id=e.id, effective_date=day, kind="change", after=after, source="backfill",
                           recorded_at=datetime.utcnow()))
    db.commit()


def hire(db, e, day, dept, **kw):
    ev(db, e, day, employed=True, department_id=dept.id, department=dept.name, employment_type="full_time",
       employment_status="confirmed", entity_id=kw.pop("entity_id", None), location_id=kw.pop("location_id", None),
       **kw)


def leave(db, e, last_day):
    ev(db, e, last_day + timedelta(days=1), employed=False, employment_status="exited")


@pytest.fixture
def depts(db):
    a, b = Department(name="Production"), Department(name="Quality")
    db.add_all([a, b])
    db.commit()
    return a, b


@pytest.fixture
def march(db, depts):
    a, b = depts
    p = {n: person(db, n) for n in ("Stays", "Moves", "Joins", "LeavesEnd", "LeftFeb", "InOut", "Rejoins", "JoinMove")}
    hire(db, p["Stays"], date(2025, 1, 1), a)
    hire(db, p["Moves"], date(2025, 1, 1), a)
    ev(db, p["Moves"], date(2026, 3, 10), department_id=b.id, department=b.name)
    hire(db, p["Joins"], date(2026, 3, 5), b)
    hire(db, p["LeavesEnd"], date(2025, 1, 1), a)
    leave(db, p["LeavesEnd"], date(2026, 3, 31))
    hire(db, p["LeftFeb"], date(2025, 1, 1), a)
    leave(db, p["LeftFeb"], date(2026, 2, 28))
    hire(db, p["InOut"], date(2026, 3, 3), a)
    leave(db, p["InOut"], date(2026, 3, 20))
    hire(db, p["Rejoins"], date(2024, 1, 1), a)
    leave(db, p["Rejoins"], date(2025, 12, 31))
    ev(db, p["Rejoins"], date(2026, 3, 15), employed=True, employment_status="confirmed")
    hire(db, p["JoinMove"], date(2026, 3, 1), a)
    ev(db, p["JoinMove"], date(2026, 3, 1), department_id=b.id, department=b.name)
    db.add(JobChange(employee_id=p["Stays"].id, kind="promotion", effective_date=date(2026, 3, 12),
                     after={"designation": "Lead"}, status="applied"))
    db.commit()
    return p


def row(out, label):
    return next(r for r in out["rows"] if r["label"] == label)


# ─────────────────────────────────────────────────────────────── S3: the movement balances

def test_movement_per_department_balances(db, march):
    out = wr.movement(db, F, T, "department")
    a, b = row(out, "Production"), row(out, "Quality")
    assert {k: a[k] for k in wr.COLUMNS} == {"opening": 3, "joiners": 2, "transfers_in": 0, "leavers": 2,
                                             "transfers_out": 1, "closing": 2, "promotions": 1}
    assert {k: b[k] for k in wr.COLUMNS} == {"opening": 0, "joiners": 2, "transfers_in": 1, "leavers": 0,
                                             "transfers_out": 0, "closing": 3, "promotions": 0}
    assert a["balanced"] and b["balanced"] and out["balanced"] and out["total"]["closing"] == 5


def test_leaver_counts_in_the_month_of_the_last_day(db, march):
    """Last day 31 March: a March leaver, out of March's closing, still on the rolls on 31 March."""
    april = wr.movement(db, date(2026, 4, 1), date(2026, 4, 30), "department")
    assert all(r["leavers"] == 0 for r in april["rows"])
    on_31 = wr.headcount(db, T, "department")
    assert {r["label"]: r["count"] for r in on_31["rows"]} == {"Production": 3, "Quality": 3}
    assert wr.movement(db, F, T)["total"]["closing"] == on_31["total"] - 1


def test_the_people_behind_a_number(db, march, depts):
    a, _ = depts
    out = wr.movement_people(db, F, T, "department", None, str(a.id), "leavers")
    assert sorted(p["name"] for p in out["people"]) == ["InOut", "LeavesEnd"]
    assert out["column_label"] == "Leavers" and out["label"] == "Production"


def test_random_histories_always_balance(db, depts):
    a, b = depts
    c = Department(name="Stores")
    db.add(c)
    db.commit()
    rnd = random.Random(74)
    for n in range(40):
        e = person(db, f"P{n}")
        day = date(2025, 1, 1) + timedelta(days=rnd.randint(0, 500))
        hire(db, e, day, rnd.choice([a, b, c]))
        for _ in range(rnd.randint(0, 4)):
            day += timedelta(days=rnd.randint(0, 60))
            kind = rnd.random()
            if kind < 0.5:
                d = rnd.choice([a, b, c])
                ev(db, e, day, department_id=d.id, department=d.name)
            elif kind < 0.75:
                leave(db, e, day)
            else:
                ev(db, e, day, employed=True)
    for frm, to in ((date(2025, 1, 1), date(2025, 6, 30)), (date(2025, 7, 1), date(2026, 3, 31)),
                    (date(2025, 3, 15), date(2025, 3, 15))):
        for by in ("department", "company", "site"):
            out = wr.movement(db, frm, to, by)
            assert out["balanced"], (frm, to, by, out)


def test_period_rules(db):
    with pytest.raises(HTTPException):
        wr.movement(db, T, F)
    with pytest.raises(HTTPException) as e:
        wr.movement(db, F, date(2027, 1, 1))
    assert e.value.detail[0]["type"] == "future_date"
    with pytest.raises(HTTPException):
        wr.movement(db, date(2020, 1, 1), date(2024, 1, 1))


# ─────────────────────────────────────────────────────────────── S5: on a past date

def test_headcount_on_a_date_follows_type_and_status_history(db, depts):
    a, _ = depts
    e = person(db, "Ravi")
    hire(db, e, date(2025, 1, 1), a, )
    ev(db, e, date(2026, 6, 1), employment_type="contract")
    ev(db, e, date(2026, 9, 1), employment_status="notice")
    by_type = lambda d: {r["key"]: r["count"] for r in wr.headcount(db, d, "employment_type")["rows"]}
    assert by_type(date(2026, 5, 31)) == {"full_time": 1}
    assert by_type(date(2026, 6, 1)) == {"contract": 1}
    status = wr.people(db, date(2026, 9, 1))["people"][0]
    assert status["employment_status"] == "Notice" and status["employment_type"] == "Contract"
    assert wr.headcount(db, date(2024, 12, 31))["total"] == 0
    with pytest.raises(HTTPException) as err:
        wr.headcount(db, date(2027, 1, 1))
    assert err.value.detail[0]["type"] == "future_date"


def test_headcount_matches_the_people_list(db, march):
    for d in (date(2026, 3, 9), T, date(2026, 4, 1)):
        assert wr.headcount(db, d)["total"] == wr.people(db, d)["total"]


def test_live_history_feeds_the_reports(db, depts, monkeypatch):
    """A change made on the profile shows on a later date, not before it."""
    a, _ = depts
    eh.install()
    e = Employee(name="Asha", email="asha@example.test", hashed_password="x", join_date=datetime(2025, 1, 1),
                 department_id=a.id, department=a.name)
    db.add(e)
    db.commit()
    db.query(EmploymentEvent).update({EmploymentEvent.recorded_at: datetime.utcnow() - timedelta(days=3)})
    db.commit()
    e.employment_type = "part_time"                       # today, 10 Nov 2026
    db.commit()
    keys = lambda d: {r["key"] for r in wr.headcount(db, d, "employment_type")["rows"]}
    assert keys(date(2026, 11, 9)) == {"full_time"} and keys(date(2026, 11, 10)) == {"part_time"}


# ─────────────────────────────────────────────────────────────── the HR scope

def test_scoped_hr_counts_people_while_they_were_in_scope(db, march, depts):
    a, b = depts
    ent = LegalEntity(name="Shreeji India", country="IN", currency="INR", timezone="Asia/Kolkata",
                      payroll_pack="india", is_default=True)
    db.add(ent)
    db.flush()
    site = db.query(Location).first()
    site.entity_id = ent.id
    hr = make_employee(db, "ScopedHr", role="admin")
    db.add(HRScope(employee_id=hr.id, entity_id=ent.id, department_id=a.id))
    db.commit()
    org_scope.apply(db, hr)
    try:
        out = wr.movement(db, F, T, "department")
    finally:
        db.info.pop(org_scope.SCOPE_KEY, None)
    assert [r["label"] for r in out["rows"]] == ["Production"]
    prod = out["rows"][0]
    assert prod["opening"] == 3 and prod["transfers_out"] == 1 and prod["balanced"]   # Moves left for Quality


# ─────────────────────────────────────────────────────────────── files

def test_files_open(db, march):
    from openpyxl import load_workbook
    import io
    wb = load_workbook(io.BytesIO(wr.movement_book(db, F, T, "department", None)))
    assert wb.active.title == "Staff Movement"
    assert [c.value for c in wb.active[3]][:2] == ["Department", "Opening"]
    wb = load_workbook(io.BytesIO(wr.people_book(db, T, None)))
    assert wb.active.max_row >= 4
