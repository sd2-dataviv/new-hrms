"""Roadmap 28 Q: salary benchmarking: the market sheet (two layouts), maps, ageing, role benchmarks, the legal
minimum's headroom, sites side by side, attrition next to pay, pay equity (small groups hidden), the revision
line, the offer warning, access and the Excel.

    pytest tests/test_benchmarks.py -v
"""
import io
from datetime import date

import pytest
from fastapi import HTTPException
from openpyxl import Workbook, load_workbook

import app.models.benchmark  # noqa: F401
import app.models.job  # noqa: F401
from app.models.exit import ExitCase
from app.models.job import PayGrade
from app.models.location import Location
from app.models.org import MinimumWage
from app.services import benchmarks as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def xlsx(rows) -> bytes:
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def people(db, n, desig, pay, gender=None, loc=None, grade=None, start=0):
    out = []
    for i in range(n):
        e = make_employee(db, f"{desig.replace(' ', '')}{gender or ''}{start + i}")
        e.designation, e.monthly_salary, e.gender = desig, float(pay + i * 100), gender
        e.location_id = loc.id if loc else None
        e.grade_id = grade.id if grade else None
        out.append(e)
    db.commit()
    return out


def sheet(db, hr, as_of=None, rows=None, basis="monthly", name="Survey 2026"):
    rows = rows or [["Job Code", "Job Title", "Region", "P25", "Median", "P75"],
                    ["W-01", "Welder", "", 22_000, 25_000, 28_000],
                    ["S-02", "Supervisor", "", 35_000, 40_000, 46_000]]
    return svc.upload(db, hr, "survey.xlsx", xlsx(rows), name, as_of or TODAY, basis=basis)


def test_reading_two_layouts_and_bad_rows(db):
    hr = make_employee(db, "Hr", role="admin")
    people(db, 1, "Welder", 20_000)
    got = sheet(db, hr)
    assert got["rows"] == 2
    assert [s["designation"] for s in got["suggested"] if s["job_title"] == "Welder"] == ["Welder"]
    # a second layout: a title line first, other names, P10 / P90, CTC, a row out of order skipped
    rows = [["Mercer TRS 2026: West India"], [],
            ["Position", "Code", "City", "10th", "Lower quartile", "50th percentile", "Upper quartile", "90th"],
            ["Fitter", "F-9", "Pune", 200_000, 240_000, "2,80,000", 320_000, 360_000],
            ["Bad", "B-1", "Pune", 1, 5, 4, 3, 2],
            ["", "", "", "", "", "", "", ""]]
    got = svc.upload(db, hr, "m.xlsx", xlsx(rows), "Mercer 2026", TODAY, basis="ctc_year")
    assert got["rows"] == 1 and got["skipped_rows"] == [5]
    with pytest.raises(HTTPException):
        svc.upload(db, hr, "x.xlsx", xlsx([["Name", "Pay"], ["A", 1]]), "Nothing", TODAY)
    with pytest.raises(HTTPException):
        svc.upload(db, hr, "x.pdf", b"%PDF", "Wrong type", TODAY)
    csv = b"title,median\nWelder,26000\n"
    assert svc.upload(db, hr, "hr.csv", csv, "HR sheet", TODAY)["rows"] == 1


def test_maps_ageing_and_the_latest_source(db):
    hr = make_employee(db, "Hr", role="admin")
    people(db, 1, "Welder", 20_000)
    old = sheet(db, hr, as_of=date(TODAY.year - 1, TODAY.month, 1), name="Old survey")
    assert svc.market_for(db, "Welder") is None                         # not mapped yet
    svc.save_maps(db, hr, [{"job_key": "w 01", "designation": "Welder"}])
    m = svc.market_for(db, "welder")
    years = (TODAY - date(TODAY.year - 1, TODAY.month, 1)).days / 365
    assert m["p50"] == pytest.approx(25_000 * 1.08 ** years, abs=0.05) and m["aged_pct"] > 7
    svc.save_settings(db, {"ageing_pct": 0})
    assert svc.market_for(db, "Welder")["p50"] == 25_000
    sheet(db, hr, rows=[["Code", "Title", "P50"], ["W-01", "Welder", 27_000]], name="New survey")
    assert svc.market_for(db, "Welder")["source"] == "New survey"     # the latest wins
    assert old["source_id"]
    with pytest.raises(HTTPException):
        svc.save_settings(db, {"ageing_pct": 80})


def test_regions_pick_the_site_row(db):
    hr = make_employee(db, "Hr", role="admin")
    pune = Location(name="Pune plant", state="Maharashtra", timezone="Asia/Kolkata")
    db.add(pune)
    db.commit()
    svc.save_settings(db, {"ageing_pct": 0})
    sheet(db, hr, rows=[["Code", "Title", "Region", "P50"], ["W", "Welder", "", 25_000], ["W", "Welder", "West", 27_000]])
    svc.save_maps(db, hr, [{"job_key": "w", "designation": "Welder"}])
    assert svc.market_for(db, "Welder")["p50"] == 25_000
    svc.save_regions(db, [{"region": "West", "location_ids": [pune.id]}])
    assert svc.market_for(db, "Welder", pune.id)["p50"] == 27_000


def test_role_benchmarks_percentiles_daily_pay_and_headroom(db):
    hr = make_employee(db, "Hr", role="admin")
    svc.save_settings(db, {"ageing_pct": 0})
    g = PayGrade(name="W2", currency="INR", min_pay=20_000, mid_pay=25_000, max_pay=30_000)
    site = Location(name="Pune plant", state="Maharashtra", timezone="Asia/Kolkata")
    db.add_all([g, site])
    db.commit()
    ws = people(db, 4, "Welder", 20_000, loc=site, grade=g)             # 20,000 .. 20,300
    d = ws[3]
    d.pay_basis, d.pay_rate, d.monthly_salary = "daily", 1_000.0, None   # 1,000 x 26 = 26,000 a month
    for e in ws:
        e.skill_grade = "skilled"
    db.add(MinimumWage(state="Maharashtra", skill_grade="skilled", monthly=18_000, daily=700,
                       effective_from=date(2025, 4, 1)))
    db.commit()
    sheet(db, hr)
    svc.save_maps(db, hr, [{"job_key": "w 01", "designation": "Welder"}])
    r = next(x for x in svc.roles(db) if x["designation"] == "Welder")
    assert r["people"] == 4 and r["site"] == "Pune plant"
    assert r["median"] == pytest.approx((20_100 + 20_200) / 2)
    assert r["p75"] > 20_200 and r["market"]["p50"] == 25_000
    assert r["vs_market_pct"] == pytest.approx(round(20_150 / 25_000 * 100, 1))
    assert r["below_p25"] == 3                                           # the day-rated one is at 26,000
    assert r["compa_median"] == pytest.approx(round((20_100 + 20_200) / 2 / 25_000, 3), abs=0.002)
    assert r["legal_minimum"] == 18_000 and r["min_headroom"] == 2_000   # the lowest: 20,000 - 18,000
    by_grade = svc.roles(db, by="grade")
    assert by_grade[-1]["grade"] == "W2" or any(x["grade"] == "W2" for x in by_grade)
    ppl = svc.people(db, "Welder")
    assert [p["position"] for p in ppl].count("below_p25") == 3 and ppl[-1]["position"] == "p50_p75"


def test_sites_side_by_side_and_attrition(db):
    hr = make_employee(db, "Hr", role="admin")
    svc.save_settings(db, {"ageing_pct": 0})
    a, b = Location(name="Plant A", state="Gujarat", timezone="Asia/Kolkata"), Location(name="Plant B", state="Gujarat", timezone="Asia/Kolkata")
    db.add_all([a, b])
    db.commit()
    people(db, 3, "Welder", 21_000, loc=a)
    left = people(db, 2, "Welder", 26_000, loc=b, start=10)
    sheet(db, hr)
    svc.save_maps(db, hr, [{"job_key": "w 01", "designation": "Welder"}])
    s = {x["site"]: x for x in svc.sites(db, "Welder")}
    assert s["Plant A"]["median"] == 21_100 and s["Plant B"]["median"] == 26_050
    low = people(db, 1, "Welder", 15_000, loc=a, start=20)[0]
    for e, st in ((low, "completed"), (left[0], "approved"), (left[1], "withdrawn")):
        db.add(ExitCase(employee_id=e.id, kind="resignation", status=st, last_day=TODAY))
    db.commit()
    att = svc.attrition(db)
    assert att == [{"designation": "Welder", "leavers": 2, "below_p25": 1, "p25_p50": 0, "p50_p75": 1,
                    "above_p75": 0, "no_market": 0}]


def test_pay_equity_hides_small_groups(db):
    people(db, 5, "Operator", 20_000, gender="female")
    people(db, 5, "Operator", 22_000, gender="male")
    people(db, 2, "Fitter", 30_000, gender="female")                    # 2 women: hidden
    people(db, 6, "Fitter", 31_000, gender="male")
    eq = svc.equity(db)
    assert [r["group"] for r in eq["rows"]] == ["Operator"] and eq["hidden_groups"] == 1
    row = eq["rows"][0]
    assert row["women_median"] == 20_200 and row["men_median"] == 22_200
    assert row["gap_pct"] == pytest.approx(round(2_000 / 22_200 * 100, 1))
    assert "name" not in row and eq["overall"]["women"] == 7
    svc.save_settings(db, {"min_group": 6})
    assert svc.equity(db)["rows"] == []
    assert svc.equity(db, by="employment_type")["by"] == "employment_type"


def test_offer_warning_and_the_revision_line(db):
    hr = make_employee(db, "Hr", role="admin")
    svc.save_settings(db, {"ageing_pct": 0})
    g = PayGrade(name="W2", currency="INR", min_pay=20_000, mid_pay=25_000, max_pay=30_000)
    db.add(g)
    db.commit()
    sheet(db, hr)
    svc.save_maps(db, hr, [{"job_key": "w 01", "designation": "Welder"}])
    low = svc.offer_check(db, "Welder", None, monthly=19_000, grade_id=g.id)
    assert low["position"] == "below_p25" and "P25" in low["warning"] and "minimum" in low["warning"]
    assert svc.offer_check(db, "Welder", None, monthly=29_000)["warning"].startswith("Above the market P75")
    assert svc.offer_check(db, "Welder", None, monthly=25_000)["warning"] is None
    assert svc.offer_check(db, "Painter", None, monthly=25_000)["market"] is None
    e = people(db, 1, "Welder", 26_000, grade=g)[0]
    m = svc.revision_market(db, e)
    assert m["position"] == "p50_p75" and m["p50"] == 25_000


def test_market_guideline_in_pay_revisions(db, monkeypatch):
    import sys
    import types

    import app.services
    from app.services import job_changes as jobs
    from app.services import pay_revision as rev_svc
    got = {}
    fake = types.SimpleNamespace(final_ratings=lambda db, cycle_id: dict(got), released_cycles=lambda db: [])
    monkeypatch.setitem(sys.modules, "app.services.performance", fake)
    monkeypatch.setattr(app.services, "performance", fake, raising=False)
    monkeypatch.setattr(jobs, "_send", lambda db, emp, text: None)
    hr = make_employee(db, "Hr", role="admin")
    hr.monthly_salary, hr.department = 50_000.0, "HR"
    g = PayGrade(name="W2", currency="INR", min_pay=20_000, mid_pay=24_000, max_pay=30_000)
    db.add(g)
    db.commit()
    boss = make_employee(db, "Boss", role="manager")
    e = people(db, 1, "Welder", 24_500, grade=g)[0]                     # above the band mid, below the market P50
    e.department, e.reporting_manager_id = "Shop", boss.id
    got[e.id] = 3
    db.commit()
    svc.save_settings(db, {"ageing_pct": 0})
    sheet(db, hr)
    svc.save_maps(db, hr, [{"job_key": "w 01", "designation": "Welder"}])
    matrix = {"3": {"below_mid": 8, "at_or_above_mid": 4}}
    rev = rev_svc.create(db, hr, {"name": "FY27", "effective_date": TODAY.isoformat(), "budget_kind": "percent",
                                  "budget_value": 5, "filters": {"departments": ["Shop"]}, "matrix": matrix,
                                  "review_cycle_id": 7})
    ln = rev.lines[0]
    assert ln.compa_ratio > 1 and ln.suggested_pct == 4
    v = rev_svc.revision_view(db, rev, hr)
    assert v["lines"][0]["market"]["position"] == "p25_p50"
    svc.save_settings(db, {"revision_market_guideline": True})
    rev_svc.refresh(db, rev)
    assert rev.lines[0].suggested_pct == 8                               # below the market P50
    assert rev_svc.revision_view(db, rev, boss)["lines"][0]["market"] is None   # managers: nothing new


def test_access_and_the_excel(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import benchmarks as router_mod
    hr = make_employee(db, "Hr", role="admin")
    helper = make_employee(db, "Helper", role="admin")
    helper.hr_role = "assistant"
    boss = make_employee(db, "Boss", role="manager")
    db.commit()
    people(db, 2, "Welder", 20_000)
    who = {"user": hr}
    api = FastAPI()
    api.include_router(router_mod.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    c = TestClient(api)
    r = c.post("/api/benchmarks/sources", data={"name": "Survey 2026", "as_of": TODAY.isoformat()},
               files={"file": ("s.xlsx", xlsx([["Code", "Title", "P25", "P50", "P75"],
                                               ["W", "Welder", 22_000, 25_000, 28_000]]), "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert c.put("/api/benchmarks/maps", json=[{"job_key": "w", "designation": "Welder"}]).json()["saved"] == 1
    assert c.get("/api/benchmarks/maps").json()["jobs"][0]["designation"] == "Welder"
    assert c.get("/api/benchmarks/roles").json()[0]["market"]["p50"] > 0
    x = c.get("/api/benchmarks/export")
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["By role", "Below market P25"]
    assert c.post("/api/benchmarks/offer-check", json={"designation": "Welder", "monthly": 15_000}).json()["warning"]
    for u in (helper, boss):
        who["user"] = u
        assert c.get("/api/benchmarks/roles").status_code == 403
        assert c.post("/api/benchmarks/offer-check", json={"designation": "Welder", "monthly": 1}).status_code == 403


def test_one_survey_job_maps_to_several_designations(db):
    hr = make_employee(db, "Hr", role="admin")
    people(db, 1, "Welder", 20_000)
    sheet(db, hr)
    svc.save_maps(db, hr, [{"job_key": "w 01", "designation": "Welder (A shift)"},
                           {"job_key": "w 01", "designation": "Welder (B shift)"}])          # one line each
    assert svc.market_for(db, "Welder (A shift)") and svc.market_for(db, "Welder (B shift)")
    assert svc.save_maps(db, hr, [{"job_key": "w 01", "designations": ["Welder", "Welder (C shift)"]}]) == 1
    assert svc.market_for(db, "Welder") and svc.market_for(db, "Welder (C shift)")
    assert svc.market_for(db, "Welder (A shift)") is None                                    # replaced as a whole
