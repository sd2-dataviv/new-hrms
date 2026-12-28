"""§78 (phase 12) R: reports on staff movements and the headcount trend (criteria 32-34).

32 the Movements dataset: joiners, rejoiners, leavers, promotions, transfers and other changes, their dates (a
   leaver on the last working day) and from / to department and site
33 a report grouped by month inside a date filter shows every month, 0 for months without rows
34 the headcount trend per month (opening, joiners, leavers, closing), its file and its endpoint

    pytest tests/test_p12_reports.py -v
"""
import io
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.job import JobChange
from app.models.workforce import EmploymentEvent
from app.services import employment_history as eh
from app.services import location_service
from app.services import report_builder as rb
from app.services import report_engine as engine
from app.services import workforce_reports as wr
from app.services.report_library import LIBRARY
from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_report_builder import TODAY, as_dicts, col, run, sample  # noqa: F401

pytestmark = pytest.mark.unit


def ev(db, e, day, kind, after, before=None, source="auto", ref=None, replaced_by=None):
    x = EmploymentEvent(employee_id=e.id, effective_date=day, kind=kind, after=after, before=before, source=source,
                        ref_type="job_change" if ref else None, ref_id=ref.id if ref else None,
                        replaced_by_id=replaced_by.id if replaced_by else None, recorded_at=datetime(2026, 11, 1))
    db.add(x)
    db.commit()
    return x


def job(db, e, kind, day, after, before, reason=None):
    jc = JobChange(employee_id=e.id, kind=kind, effective_date=day, after=after, before=before, reason=reason,
                   status="applied")
    db.add(jc)
    db.commit()
    return jc


@pytest.fixture
def s(db):
    db.info[eh.OFF] = True                           # only the entries written here
    s = sample(db)
    ev(db, s.ravi, date(2026, 3, 2), "hire", {"employed": True, "department": "Assembly", "department_id": 1,
                                              "location_id": s.office.id, "entity_id": s.india.id,
                                              "designation": "Fitter"}, source="hire")
    move = job(db, s.sita, "transfer", date(2026, 4, 10), {"location_id": s.plant.id}, {"location_id": s.office.id})
    ev(db, s.sita, date(2026, 4, 10), "change", {"department_id": 1, "department": "Assembly", "location_id": s.plant.id},
       {"department_id": 2, "department": "Stores", "location_id": s.office.id}, source="job_change", ref=move)
    ev(db, s.boss, date(2026, 5, 5), "status", {"employment_status": "confirmed"}, {"employment_status": "probation"},
       source="probation")
    up = job(db, s.ravi, "promotion", date(2026, 6, 1), {"designation": "Lead"}, {"designation": "Fitter"},
             reason="Led the line change-over")
    promo = ev(db, s.ravi, date(2026, 6, 1), "change", {"designation": "Lead"}, {"designation": "Fitter"},
               source="job_change", ref=up)
    ev(db, s.ravi, date(2026, 5, 1), "change", {"designation": "Typo"}, {"designation": "Fitter"}, replaced_by=promo)
    ev(db, s.amir, date(2026, 7, 1), "leave", {"employed": False, "employment_status": "exited"},
       {"employed": True, "employment_status": "notice"}, source="exit")
    ev(db, s.hr, date(2026, 8, 3), "change", {"department_id": 9, "department": "HR"},
       {"department_id": None, "department": None})
    ev(db, s.amir, date(2026, 9, 1), "rehire", {"employed": True, "employment_status": "confirmed"},
       {"employed": False, "employment_status": "exited"}, source="hire")
    return s


MOVES = {"dataset": "movements", "fields": ["date", "employee_name", "movement", "from_department", "to_department",
                                            "from_site", "to_site", "from_designation", "to_designation", "job_change"],
         "sort": [{"field": "date", "dir": "asc"}]}


# ─────────────────────────────────────────────────────────────── 32: the Movements dataset

def test_the_movements_dataset(db, s):
    rows = as_dicts(run(db, s.hr, MOVES))
    assert [(r["date"], r["employee_name"], r["movement"]) for r in rows] == [
        (date(2026, 3, 2), "Ravi", "joiner"), (date(2026, 4, 10), "Sita", "transfer"), (date(2026, 5, 5), "Bala", "other"),
        (date(2026, 6, 1), "Ravi", "promotion"), (date(2026, 6, 30), "Amir", "leaver"),   # the last working day
        (date(2026, 8, 3), "Hema", "transfer"), (date(2026, 9, 1), "Amir", "rejoiner")]   # the replaced entry: gone
    joiner, transfer, _, promotion, leaver, moved, _ = rows
    assert (joiner["to_department"], joiner["to_site"], joiner["to_designation"]) == ("Assembly", "Head Office", "Fitter")
    assert (transfer["from_department"], transfer["to_department"], transfer["from_site"], transfer["to_site"],
            transfer["job_change"]) == ("Stores", "Assembly", "Head Office", "Plant 2", "transfer")
    assert (promotion["from_designation"], promotion["to_designation"]) == ("Fitter", "Lead")
    assert (moved["from_department"], moved["to_department"], moved["job_change"]) == (None, "HR", None)
    assert leaver["from_department"] is None and leaver["to_site"] is None
    extra = as_dicts(run(db, s.hr, {"dataset": "movements", "fields": ["employee_name", "effective_date", "event",
                                                                        "source", "reason", "to_company"],
                                    "filters": [{"field": "movement", "op": "in", "value": ["promotion", "leaver"]}],
                                    "sort": [{"field": "effective_date", "dir": "asc"}]}))
    assert extra == [{"employee_name": "Ravi", "effective_date": date(2026, 6, 1), "event": "change",
                      "source": "job_change", "reason": "Led the line change-over", "to_company": None},
                     {"employee_name": "Amir", "effective_date": date(2026, 7, 1), "event": "leave", "source": "exit",
                      "reason": None, "to_company": None}]
    june = run(db, s.hr, {**MOVES, "filters": [{"field": "date", "op": "relative", "value": "last_quarter"}]})
    assert col(june, "employee_name") == ["Hema", "Amir"]                    # Q3: Amir's leaving counts in June
    assert col(run(db, s.hr, {**MOVES, "filters": [{"field": "date", "op": "between",
                                                    "value": ["2026-06-30", "2026-06-30"]}]}), "movement") == ["leaver"]


def test_movements_are_registered(db, s):
    ds = rb.CATALOGUE["movements"]
    assert rb._ROLE_AREA["movements"] == "joining" and not ds.hr_only and ds.area is None
    assert ds.by_key["movement"].options == ("joiner", "rejoiner", "leaver", "promotion", "transfer", "other")
    ctx = rb.Ctx(db, TODAY)
    ctx.dialect = "postgresql"
    sql = str(rb._base(ctx, ds, rb.audience(db, s.hr), [ds.by_key["date"].expr(ctx), ds.by_key["to_site"].expr(ctx)],
                       [], "all").compile(dialect=postgresql.dialect()))
    assert "->>" in sql and "json_extract" not in sql and "replaced_by_id IS NULL" in sql
    lib = {x["key"]: x for x in LIBRARY}
    assert lib["headcount_trend"]["link"] == "/workforce-reports?tab=trend"
    promos = as_dicts(run(db, s.hr, lib["promotions_this_year"]["definition"]))
    assert [(r["employee_name"], r["to_designation"]) for r in promos] == [("Ravi", "Lead")]
    moves = as_dicts(run(db, s.hr, lib["transfers_this_year"]["definition"]))
    assert [r["employee_name"] for r in moves] == ["Hema", "Sita"]
    by_month = run(db, s.hr, lib["movements_by_month"]["definition"])
    assert by_month.total == 12 * 6 and sum(col(by_month, "count")) == 7       # every month of 2026, each movement


def test_a_manager_sees_only_their_teams_movements(db, s):
    saved = rb.create_report(db, s.hr, name="Team moves", definition=MOVES)
    rb.share_report(db, s.hr, saved, [s.boss.id], False)
    res = rb.execute(db, s.boss, saved.definition, report=saved, today=TODAY)
    assert sorted(set(col(res, "employee_name"))) == ["Ravi", "Sita"]


# ─────────────────────────────────────────────────────────────── 33: every month, 0 without rows

MONTHLY = {"dataset": "movements", "group_by": [{"field": "date", "bucket": "month"}], "aggregates": [{"fn": "count"}],
           "filters": [{"field": "date", "op": "between", "value": ["2026-01-01", "2026-12-31"]}]}


def test_every_month_of_the_filter_shows(db, s):
    res = run(db, s.hr, MONTHLY)
    assert [(r["date__month"], r["count"]) for r in as_dicts(res)] == [
        ("2026-01", 0), ("2026-02", 0), ("2026-03", 1), ("2026-04", 1), ("2026-05", 1), ("2026-06", 2), ("2026-07", 0),
        ("2026-08", 1), ("2026-09", 1), ("2026-10", 0), ("2026-11", 0), ("2026-12", 0)]
    assert res.total == 12
    top = as_dicts(run(db, s.hr, {**MONTHLY, "sort": [{"field": "count", "dir": "desc"}]}))
    assert top[0] == {"date__month": "2026-06", "count": 2} and top[-1]["count"] == 0
    preview = run(db, s.hr, {**MONTHLY, "filters": [{"field": "date", "op": "relative", "value": "this_year"}]},
                  preview=True)
    assert preview.total == 12 and len(preview.rows) == 12


def test_two_groups_fill_each_value_and_the_pivot_has_every_month(db, s):
    d = {**MONTHLY, "group_by": [{"field": "date", "bucket": "month"}, {"field": "movement"}],
         "filters": [{"field": "date", "op": "between", "value": ["2026-03-01", "2026-06-30"]}]}
    rows = {(r["date__month"], r["movement"]): r["count"] for r in as_dicts(run(db, s.hr, d))}
    assert len(rows) == 4 * 5                                     # 4 months x the 5 movements seen in them
    assert rows[("2026-03", "joiner")] == 1 and rows[("2026-04", "joiner")] == 0 and rows[("2026-06", "leaver")] == 1
    piv = run(db, s.hr, {**d, "group_by": [{"field": "movement"}, {"field": "date", "bucket": "month"}],
                         "pivot": {"column": "date__month"}, "totals": True})
    assert [c.label for c in piv.columns][1:5] == ["2026-03", "2026-04", "2026-05", "2026-06"]
    assert piv.totals[-1] == 5


def test_sums_are_zero_and_averages_blank_in_a_month_without_rows(db, s):
    res = as_dicts(run(db, s.hr, {"dataset": "attendance", "group_by": [{"field": "date", "bucket": "month"}],
                                  "aggregates": [{"fn": "count"}, {"fn": "sum", "field": "overtime_hours"},
                                                 {"fn": "avg", "field": "worked_hours"}],
                                  "filters": [{"field": "date", "op": "relative", "value": "this_year"}]}))
    assert len(res) == 12
    assert res[0] == {"date__month": "2026-01", "count": 0, "sum__overtime_hours": 0.0, "avg__worked_hours": None}
    assert res[9]["count"] == 5 and res[10]["count"] == 1


def test_no_fill_without_a_closed_date_range(db, s):
    plain = {"dataset": "movements", "group_by": [{"field": "date", "bucket": "month"}], "aggregates": [{"fn": "count"}]}
    assert run(db, s.hr, plain).total == 6                                    # the months with rows only
    after = {**plain, "filters": [{"field": "date", "op": "after", "value": "2026-01-01"}]}
    assert run(db, s.hr, after).total == 6
    either = {**MONTHLY, "match": "any", "filters": MONTHLY["filters"] + [{"field": "movement", "op": "in",
                                                                          "value": ["joiner"]}]}
    assert run(db, s.hr, either).total == 6
    assert engine.month_span(rb.validate(MONTHLY)) == (0, "date")
    assert engine.month_span(rb.validate(plain)) is None
    by_year = {**MONTHLY, "group_by": [{"field": "date", "bucket": "year"}]}
    assert as_dicts(run(db, s.hr, by_year)) == [{"date__year": "2026", "count": 7}]


# ─────────────────────────────────────────────────────────────── 34: the headcount trend

@pytest.fixture
def clock(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(timezone.utc))


def joined(db, name, day, kind="hire", **after):
    db.info[eh.OFF] = True
    e = Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x")
    db.add(e)
    db.commit()
    ev(db, e, day, kind, {"employed": True, "employment_status": "confirmed", **after}, source="backfill")
    return e


def left(db, e, last_day):
    ev(db, e, last_day + timedelta(days=1), "leave", {"employed": False, "employment_status": "exited"},
       {"employed": True}, source="backfill")


def test_the_trend_per_month(db, clock):
    joined(db, "Asha", date(2025, 1, 1))
    left(db, joined(db, "Bala", date(2025, 1, 1)), date(2026, 2, 15))
    joined(db, "Chand", date(2026, 3, 5))
    left(db, joined(db, "Dev", date(2026, 1, 20)), date(2026, 3, 31))
    esha = joined(db, "Esha", date(2024, 1, 1))
    left(db, esha, date(2025, 12, 31))
    ev(db, esha, date(2026, 2, 10), "rehire", {"employed": True}, {"employed": False}, source="backfill")
    t = wr.trend(db, date(2026, 1, 1), date(2026, 3, 31))
    assert [(r["label"], r["opening"], r["joiners"], r["leavers"], r["closing"]) for r in t["rows"]] == [
        ("Jan 2026", 2, 1, 0, 3), ("Feb 2026", 3, 1, 1, 3), ("Mar 2026", 3, 1, 1, 3)]
    assert t["total"] == {"opening": 2, "joiners": 3, "transfers_in": 0, "leavers": 2, "transfers_out": 0,
                          "closing": 3} and t["balanced"]
    m = wr.movement(db, date(2026, 1, 1), date(2026, 3, 31), "company")["total"]
    assert (m["opening"], m["joiners"], m["leavers"], m["closing"]) == (2, 3, 2, 3)     # the same as the movement
    part = wr.trend(db, date(2026, 1, 15), date(2026, 2, 28))["rows"]
    assert (part[0]["from"], part[0]["to"], part[0]["opening"], part[0]["closing"]) == ("2026-01-15", "2026-01-31", 2, 3)
    assert part[1]["month"] == "2026-02" and part[1]["to"] == "2026-02-28"
    year = wr.trend(db, date(2025, 11, 1), date(2026, 11, 10))
    assert len(year["rows"]) == 13 and year["rows"][1]["leavers"] == 1 and year["rows"][-1]["closing"] == 3


def test_a_company_trend_counts_moves_as_transfers(db, clock):
    joined(db, "Asha", date(2025, 1, 1), entity_id=101)
    farid = joined(db, "Farid", date(2025, 1, 1), entity_id=101)
    ev(db, farid, date(2026, 2, 1), "change", {"entity_id": 102}, {"entity_id": 101})
    one = wr.trend(db, date(2026, 1, 1), date(2026, 2, 28), entity_id=101)
    assert [(r["opening"], r["transfers_out"], r["closing"]) for r in one["rows"]] == [(2, 0, 2), (2, 1, 1)]
    two = wr.trend(db, date(2026, 1, 1), date(2026, 2, 28), entity_id=102)
    assert [(r["opening"], r["transfers_in"], r["closing"]) for r in two["rows"]] == [(0, 0, 0), (0, 1, 1)]
    assert one["balanced"] and two["balanced"]
    both = wr.trend(db, date(2026, 1, 1), date(2026, 2, 28))
    assert both["total"]["transfers_in"] == both["total"]["transfers_out"] == 0


def test_trend_period_rules(db, clock):
    with pytest.raises(HTTPException):
        wr.trend(db, date(2026, 3, 1), date(2026, 2, 1))
    with pytest.raises(HTTPException) as e:
        wr.trend(db, date(2026, 1, 1), date(2026, 11, 11))
    assert e.value.detail[0]["type"] == "future_date"
    with pytest.raises(HTTPException):
        wr.trend(db, date(2020, 1, 1), date(2024, 1, 1))
    empty = wr.trend(db, date(2026, 1, 1), date(2026, 1, 31))
    assert empty["rows"][0]["closing"] == 0 and empty["balanced"]


def test_the_trend_endpoint_and_file(db, clock):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from openpyxl import load_workbook

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import analytics_workforce as router
    joined(db, "Asha", date(2025, 1, 1))
    hr = make_employee(db, "Hema", role="admin")
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    client = TestClient(api)
    r = client.get("/api/analytics/workforce/trend", params={"from": "2026-01-01", "to": "2026-03-31"})
    assert r.status_code == 200 and [x["closing"] for x in r.json()["rows"]] == [1, 1, 1]
    assert client.get("/api/analytics/workforce/trend", params={"from": "2026-01-01", "to": "2027-01-31"}).status_code == 422
    f = client.get("/api/analytics/workforce/trend.xlsx", params={"from": "2026-01-01", "to": "2026-03-31"})
    assert f.status_code == 200 and 'filename="headcount-trend-2026-01-01-2026-03-31.xlsx"' in f.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(f.content)).active
    assert ws.title == "Headcount Trend"
    values = [[c.value for c in row] for row in ws.iter_rows()]
    assert ["Month", "Opening", "Joiners", "Transfers In", "Leavers", "Transfers Out", "Closing"] in values
    assert ["Jan 2026", 1, 0, 0, 0, 0, 1] in values
    seen = db.query(AuditLog).filter(AuditLog.action == "workforce_report_viewed").all()
    assert {a.details["report"] for a in seen} == {"trend", "trend.xlsx"}
