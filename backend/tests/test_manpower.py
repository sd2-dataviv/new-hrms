"""34 B: manpower planning and the headcount budget. Versions and the lock, approval levels, over-plan
requisitions (one extra level), replacements, no plan = as before, plan vs actual, scoped HR and Excel.

    pytest tests/test_manpower.py -v
"""
import asyncio
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.models.candidate import Candidate
from app.models.department import Department
from app.models.location import Location
from app.models.manpower import HeadcountPlan
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.payroll import PayrollRecord
from app.services import manpower, org_scope, workflow
from app.services import recruit_vacancies as vac_svc
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit
NEED = date(2026, 6, 15)          # in FY 2026-27 (April to March)
REQ_NEED = max(NEED, date.today() + timedelta(days=1))    # a requisition is not needed in the past (QA-37)


@pytest.fixture
def w(db):
    ind = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", is_default=True)
    gulf = LegalEntity(name="Gulf Co", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[4],
                       payroll_pack="uae")
    db.add_all([ind, gulf])
    db.flush()
    ho = db.query(Location).first()
    ho.entity_id = ind.id
    p2 = Location(name="Plant 2", timezone="Asia/Kolkata", entity_id=ind.id, is_active=True)
    dxb = Location(name="Dubai", timezone="Asia/Dubai", entity_id=gulf.id, is_active=True)
    prod, qa = Department(name="Production"), Department(name="Quality")
    db.add_all([p2, dxb, prod, qa])
    db.commit()
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hrtwo", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    fin = make_employee(db, "Fin", role="manager")
    gulf_hr = make_employee(db, "Gulfhr", role="admin")
    db.add(HRScope(employee_id=gulf_hr.id, entity_id=gulf.id))
    prod.head_id = boss.id
    for e in (hr, hr2, boss, fin):
        e.location_id = ho.id
    gulf_hr.location_id = dxb.id
    db.commit()
    yield type("W", (), dict(ind=ind, gulf=gulf, ho=ho, p2=p2, dxb=dxb, prod=prod, qa=qa, hr=hr, hr2=hr2, boss=boss,
                             fin=fin, gulf_hr=gulf_hr))
    db.info.pop(org_scope.SCOPE_KEY, None)


def err(fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


def welder_line(w, heads=3, ctc=30000):
    return {"department_id": w.prod.id, "location_id": w.ho.id, "designation": "Welder", "headcount": [heads] * 12,
            "ctc_monthly": ctc}


def approved_plan(db, w, lines=None):
    p = manpower.plan_create(db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026, "lines": lines or [welder_line(w)]})
    manpower.plan_submit(db, w.hr, p)
    manpower.plan_decide(db, w.hr2, p, True)
    return p


def worker(db, w, name, dept=None, loc=None, desig="Welder", active=True, joined=None):
    e = make_employee(db, name)
    e.department_id = (dept or w.prod).id
    e.location_id = (loc or w.ho).id
    e.designation, e.is_active, e.join_date = desig, active, joined
    db.commit()
    return e


def req(db, w, by, heads=1, reason="new", desig="Welder", needed=REQ_NEED, **kw):
    r = vac_svc.requisition_save(db, by, {"location_id": w.ho.id, "department_id": w.prod.id, "designation": desig,
                                          "headcount": heads, "reason": reason, "needed_by": needed,
                                          "job_description": "The work, the shift and what we look for.", **kw})
    vac_svc.requisition_act(db, by, r, "submit")
    return r


# ─────────────────────────────────────────────── versions and the lock

def test_plan_versions_lock_and_supersede(db, w):
    p = manpower.plan_create(db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026, "name": "FY27"})
    assert (p.status, p.version, p.start_month, p.currency) == ("draft", 1, 4, "INR")
    assert err(manpower.plan_submit, db, w.hr, p).status_code == 422                     # no lines yet
    assert err(manpower.plan_update, db, w.hr, p, {"lines": [{"headcount": [1] * 12}]}).status_code == 422
    assert err(manpower.plan_update, db, w.hr, p, {"lines": [{**welder_line(w), "headcount": [1] * 4}]}).status_code == 422
    assert err(manpower.plan_update, db, w.hr, p, {"lines": [{**welder_line(w), "location_id": w.dxb.id}]}).status_code == 422
    manpower.plan_update(db, w.hr, p, {"lines": [welder_line(w)]})
    assert err(manpower.plan_create, db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026}).status_code == 409
    manpower.plan_submit(db, w.hr, p)
    assert err(manpower.plan_update, db, w.hr, p, {"name": "x"}).status_code == 409
    manpower.plan_decide(db, w.hr2, p, True)
    assert p.status == "approved" and p.locked_at is not None and p.approved_by == w.hr2.id
    assert err(manpower.plan_update, db, w.hr, p, {"lines": []}).status_code == 409        # locked
    assert manpower.current_plan(db, w.ind.id, NEED) is p
    v2 = manpower.plan_revise(db, w.hr, p)
    assert (v2.version, v2.parent_id, v2.status, len(v2.lines)) == (2, p.id, "draft", 1)
    assert err(manpower.plan_revise, db, w.hr, p).status_code == 409                     # v2 is open
    manpower.plan_update(db, w.hr, v2, {"lines": [welder_line(w, heads=5)]})
    assert manpower.current_plan(db, w.ind.id, NEED) is p                              # v1 stays in force
    manpower.plan_submit(db, w.hr, v2)
    manpower.plan_decide(db, w.hr2, v2, True)
    db.refresh(p)
    assert p.status == "superseded" and p.lines[0].headcount == [3] * 12                 # the old one is kept
    assert manpower.current_plan(db, w.ind.id, NEED) is v2
    assert manpower.current_plan(db, w.ind.id, date(2027, 4, 1)) is None                 # next year: no plan
    view = manpower.plan_view(db, v2)
    assert view["fy_label"] == "2026-27" and view["periods"][0] == "Apr 2026" and view["annual_budget"] == 5 * 12 * 30000
    assert [x.version for x in manpower.list_plans(db, w.ind.id)] == [2, 1]


def test_quarter_plan_and_gulf_calendar_year(db, w):
    p = manpower.plan_create(db, w.hr, {"entity_id": w.gulf.id, "fy_start": 2026, "granularity": "quarter",
                                        "lines": [{"location_id": w.dxb.id, "headcount": [1, 2, 3, 4], "ctc_monthly": 5000}]})
    assert p.start_month == 1 and p.currency == "AED"
    assert manpower.monthly(p.lines[0], "quarter") == [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4]
    assert manpower.plan_view(db, p)["periods"] == ["Q1", "Q2", "Q3", "Q4"]


# ─────────────────────────────────────────────── approval levels

def test_company_levels_department_head_finance_group_hr(db, w):
    with pytest.raises(HTTPException):
        manpower.save_settings(db, {"levels": [{"name": "Fin", "who": "people", "people": []}]})
    manpower.save_settings(db, {"levels": [{"name": "Department head", "who": "department_head"},
                                           {"name": "Finance", "who": "people", "people": [w.fin.id]},
                                           {"name": "Group HR", "who": "group_hr"}]})
    p = manpower.plan_create(db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026, "lines": [welder_line(w)]})
    manpower.plan_submit(db, w.hr, p)
    assert p.approval["step"] == 0 and manpower.plan_view(db, p)["waiting_for"] == "Department head"
    assert db.query(Notification).filter_by(employee_id=w.boss.id, title="Headcount plan to approve").count() == 1
    assert [i["id"] for i in manpower.inbox_items(db, w.boss)] == [p.id]
    assert manpower.inbox_items(db, w.hr2) == []
    assert err(manpower.plan_decide, db, w.hr2, p, True).status_code == 403              # not the head
    manpower.plan_decide(db, w.boss, p, True)
    assert err(manpower.plan_decide, db, w.boss, p, True).status_code == 403             # Finance's step now
    manpower.plan_decide(db, w.fin, p, True)
    assert manpower.plan_view(db, p)["waiting_for"] == "Group HR"
    assert err(manpower.plan_decide, db, w.hr, p, True).status_code == 403               # their own plan
    assert err(manpower.plan_decide, db, w.gulf_hr, p, True).status_code == 403          # not Group HR
    assert err(manpower.plan_decide, db, w.hr2, p, False).status_code == 422             # a reason to reject
    manpower.plan_decide(db, w.hr2, p, False, "Too many welders")
    assert p.status == "draft" and p.decision_note == "Too many welders"
    assert [h["action"] for h in p.approval["history"]] == ["approve", "approve", "reject"]
    manpower.plan_submit(db, w.hr, p)                                                      # a new round from the start
    assert p.approval["step"] == 0
    for who in (w.boss, w.fin, w.hr2):
        manpower.plan_decide(db, who, p, True)
    assert p.status == "approved" and p.locked_at is not None and len(p.approval["history"]) == 6


def test_reminders_see_the_plan_and_scoped_hr_is_not_an_hr_approver(db, w):
    p = manpower.plan_create(db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026, "lines": [welder_line(w)]})
    manpower.plan_submit(db, w.hr, p)
    assert w.gulf_hr.id not in manpower.eligible_ids(db, {"who": "hr"}, w.ind.id)
    assert w.gulf_hr.id in manpower.eligible_ids(db, {"who": "hr"}, w.gulf.id)
    assert "headcount_plan" in workflow.sla_settings(db)
    kinds = [x[0] for x in workflow._pending(db)]
    assert "headcount_plan" in kinds


# ─────────────────────────────────────────────── requisitions against the plan

def test_requisition_over_plan_needs_one_extra_level(db, w):
    approved_plan(db, w)                                                                  # 3 welders at HO
    worker(db, w, "Weld1")
    inside = req(db, w, w.boss, heads=2)
    assert inside.over_plan_by == 0 and inside.plan_check["room"] == 2 and inside.plan_check["planned"] == 3
    vac_svc.requisition_act(db, w.hr, inside, "approve")
    assert inside.status == "approved" and inside.first_approved_by is None              # normal approval
    over = req(db, w, w.boss, heads=2)
    assert over.over_plan_by == 2 and over.plan_check["committed"] == 3
    view = vac_svc.requisition_view(db, over)                                            # 48 B1: the extra level first
    assert view["waiting_for"] == "Group HR" and view["over_plan_by"] == 2
    item, = [i for i in vac_svc.inbox_items(db, w.hr2) if i["id"] == over.id]
    assert "Over plan by 2" in item["subtitle"] and "Group HR step" in item["subtitle"]
    assert db.query(Notification).filter_by(employee_id=w.hr2.id, title="Requisition over the headcount plan").count() == 1
    assert err(vac_svc.requisition_act, db, w.gulf_hr, over, "approve").status_code == 403
    vac_svc.requisition_act(db, w.hr2, over, "approve")
    assert over.status == "pending" and over.head_approved_by == w.hr2.id
    assert vac_svc.requisition_view(db, over)["waiting_for"] == "HR"
    assert db.query(Notification).filter_by(employee_id=w.boss.id, title="Requisition approved").count() == 1  # only `inside`
    assert err(vac_svc.requisition_act, db, w.hr2, over, "approve").status_code == 403   # another HR person
    assert [i["id"] for i in vac_svc.inbox_items(db, w.hr) if i["kind"] == "requisition"] == [over.id]
    vac_svc.requisition_act(db, w.hr, over, "approve")                                   # HR is final
    assert over.status == "approved" and over.decided_by == w.hr.id
    part = req(db, w, w.boss, heads=1, desig="Fitter")                                   # no line for fitters
    assert part.over_plan_by == 1 and part.plan_check["line_id"] is None


def test_over_plan_extra_level_can_be_finance_people(db, w):
    manpower.save_settings(db, {"over_plan": {"name": "Finance", "who": "people", "people": [w.fin.id]}})
    approved_plan(db, w, [welder_line(w, heads=1)])
    r = req(db, w, w.boss, heads=3)
    assert r.over_plan_by == 2
    assert err(vac_svc.requisition_act, db, w.hr, r, "approve").status_code == 403       # Finance first
    assert manpower.can_decide_over_plan(db, w.fin, r) and not manpower.can_decide_over_plan(db, w.hr2, r)
    assert err(vac_svc.requisition_act, db, w.fin, r, "reject").status_code == 422
    vac_svc.requisition_act(db, w.fin, r, "reject", "No budget this year")
    assert r.status == "rejected" and r.decision_note == "No budget this year"


def test_replacement_does_not_use_the_plan(db, w):
    approved_plan(db, w, [welder_line(w, heads=1)])
    worker(db, w, "Weld1")
    gone = worker(db, w, "Gone", active=False)
    r = req(db, w, w.boss, heads=1, reason="replacement", replacing_id=gone.id)
    assert r.plan_check is None and r.over_plan_by is None and r.plan_id is None
    vac_svc.requisition_act(db, w.hr, r, "approve")
    assert r.status == "approved"
    p = manpower.current_plan(db, w.ind.id, NEED)
    out = manpower.plan_vs_actual(db, p, NEED, "line")
    assert out["total"]["open_requisitions"] == 0                                        # not counted
    seasonal = req(db, w, w.boss, heads=1, reason="seasonal")
    assert seasonal.over_plan_by == 1 and seasonal.plan_check["committed"] == 1          # the replacement isn't in


def test_no_approved_plan_keeps_requisitions_as_today(db, w):
    p = manpower.plan_create(db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026, "lines": [welder_line(w, heads=0)]})
    manpower.plan_submit(db, w.hr, p)                                                    # submitted, not approved
    r = req(db, w, w.boss, heads=5)
    assert (r.plan_check, r.plan_id, r.over_plan_by) == (None, None, None)
    vac_svc.requisition_act(db, w.hr, r, "approve")
    assert r.status == "approved" and r.first_approved_by is None
    manpower.plan_decide(db, w.hr2, p, True)
    later = req(db, w, w.boss, heads=1, needed=date(2027, 5, 1))                         # next FY: no plan
    assert later.over_plan_by is None
    vac_svc.requisition_act(db, w.hr, later, "approve")
    assert later.status == "approved"


# ─────────────────────────────────────────────── plan vs actual

def test_plan_vs_actual_numbers(db, w):
    lines = [welder_line(w, heads=4, ctc=30000),
             {"department_id": w.qa.id, "headcount": [2] * 12, "ctc_monthly": 20000}]   # Quality, any site
    p = approved_plan(db, w, lines)
    a = worker(db, w, "Weld1", joined=datetime(2026, 5, 2))
    b = worker(db, w, "Weld2")
    worker(db, w, "Old", active=False)
    q = worker(db, w, "Insp", dept=w.qa, loc=w.p2, desig="Inspector")
    x = worker(db, w, "Store", dept=w.qa, loc=w.p2, desig="Inspector")
    u = worker(db, w, "Packer", dept=w.prod, loc=w.p2, desig="Packer")                   # not in the plan
    db.add(Candidate(name="Cand", phone="9000000001", location_id=w.ho.id, department="Production", designation="Welder",
                     joining_date=date(2026, 7, 1), status="accepted"))
    db.commit()
    open_req = req(db, w, w.boss, heads=1)
    vac_svc.requisition_act(db, w.hr, open_req, "approve")
    for e, cost in ((a, 31000), (b, 29000), (q, 21000), (u, 15000)):
        for m in (4, 5):
            db.add(PayrollRecord(employee_id=e.id, year=2026, month=m, gross_salary=cost - 1000, employer_pf=1000))
    db.add(PayrollRecord(employee_id=x.id, year=2026, month=7, gross_salary=99999))     # after as_of: not counted
    db.commit()
    out = manpower.plan_vs_actual(db, p, date(2026, 5, 15), "line")
    assert out["month"] == "May 2026"
    weld = [r for r in out["rows"] if r["designation"] == "Welder"][0]
    assert (weld["planned"], weld["active"], weld["accepted_offers"], weld["open_requisitions"], weld["joiners"]) == (4, 2, 1, 1, 1)
    assert weld["variance"] == 2 and weld["projected"] == 4 and weld["over_plan"] == 0
    assert weld["budget_to_date"] == 2 * 4 * 30000 and weld["annual_budget"] == 12 * 4 * 30000
    assert weld["actual_cost"] == 2 * (31000 + 29000)
    assert weld["cost_variance"] == 240000 - 120000 and weld["budget_used_pct"] == round(120000 * 100 / 1440000, 1)
    qa = [r for r in out["rows"] if r["department"] == "Quality"][0]
    assert (qa["planned"], qa["active"], qa["actual_cost"]) == (2, 2, 42000)
    unplanned = [r for r in out["rows"] if not r["in_plan"] and r["designation"] == "Packer"]
    assert len(unplanned) == 1 and unplanned[0]["active"] == 1 and unplanned[0]["location"] == "Plant 2"
    assert unplanned[0]["variance"] == -1 and unplanned[0]["actual_cost"] == 30000
    assert out["total"]["actual_cost"] == 120000 + 42000 + 30000 and out["total"]["planned"] == 6
    by_site = manpower.plan_vs_actual(db, p, date(2026, 5, 15), "site")
    sites = {r["location"] or "Any site": r for r in by_site["rows"]}
    assert sites["Head Office"]["active"] == 2 + 4 and sites["Plant 2"]["active"] == 1        # HR people sit at HO
    assert sites["Any site"]["active"] == 2                                                   # the Quality line
    by_dept = manpower.plan_vs_actual(db, p, date(2026, 5, 15), "department")
    prod = [r for r in by_dept["rows"] if r["department"] == "Production" and r["in_plan"]][0]
    assert prod["planned"] == 4 and prod["active"] == 3                                    # with the Packer
    ent = manpower.plan_vs_actual(db, p, date(2026, 5, 15), "entity")
    assert len(ent["rows"]) == 1 and ent["total"]["actual_cost"] == out["total"]["actual_cost"]
    s = out["series"]
    assert s[0]["month"] == "Apr 26" and s[1]["paid_heads"] == 4 and s[1]["actual_cost"] == 96000 and s[2]["actual_cost"] is None
    assert s[0]["planned"] == 6 and s[0]["budget"] == 4 * 30000 + 2 * 20000


# ─────────────────────────────────────────────── scoped HR

def test_scoped_hr_sees_only_their_companies(db, w):
    ind_plan = manpower.plan_create(db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026, "lines": [welder_line(w)]})
    org_scope.apply(db, w.gulf_hr)
    try:
        assert manpower.list_plans(db) == []
        assert err(manpower.get_plan, db, ind_plan.id).status_code == 404
        assert err(manpower.plan_create, db, w.gulf_hr, {"entity_id": w.ind.id, "fy_start": 2026}).status_code == 403
        g = manpower.plan_create(db, w.gulf_hr, {"fy_start": 2026, "lines": [
            {"location_id": w.dxb.id, "designation": "Driver", "headcount": [2] * 12, "ctc_monthly": 4000}]})
        assert g.entity_id == w.gulf.id and [p.id for p in manpower.list_plans(db)] == [g.id]
        with pytest.raises(HTTPException):
            manpower.plan_update(db, w.gulf_hr, g, {"lines": [{"location_id": w.ho.id, "headcount": [1] * 12}]})
    finally:
        db.info.pop(org_scope.SCOPE_KEY, None)
    assert {p.id for p in manpower.list_plans(db)} == {ind_plan.id, g.id}               # Group HR sees both


# ─────────────────────────────────────────────── Excel

def test_excel_round_trip_and_bad_rows(db, w):
    lines = [welder_line(w, heads=3, ctc=30000),
             {"department_id": w.qa.id, "location_id": w.p2.id, "headcount": list(range(12)), "ctc_monthly": 20500.5,
              "note": "=cmd"},
             {"designation": "Driver", "headcount": [1] * 12, "ctc_monthly": 0}]
    p = approved_plan(db, w, lines)
    data = manpower.export_xlsx(db, p)
    v2 = manpower.plan_revise(db, w.hr, p)
    manpower.plan_update(db, w.hr, v2, {"lines": []})
    assert manpower.import_xlsx(db, w.hr, v2, data) == {"lines": 3}
    key = lambda ln: (ln.department_id or 0, ln.location_id or 0, ln.designation or "")  # noqa: E731
    got = sorted(((key(ln), ln.headcount, ln.ctc_monthly, ln.note) for ln in v2.lines))
    want = sorted(((key(ln), ln.headcount, ln.ctc_monthly, ln.note) for ln in p.lines))
    assert got == want
    assert err(manpower.import_xlsx, db, w.hr, p, data).status_code == 409               # p is locked
    from openpyxl import load_workbook
    import io
    wb = load_workbook(io.BytesIO(data))
    ws = wb["Plan"]
    ws.cell(row=4, column=1, value="Paint shop")
    ws.cell(row=5, column=2, value="Dubai")
    buf = io.BytesIO()
    wb.save(buf)
    e = err(manpower.import_xlsx, db, w.hr, v2, buf.getvalue())
    msgs = [d["msg"] for d in e.detail]
    assert any("Paint shop" in m for m in msgs) and any("Dubai" in m for m in msgs)
    assert err(manpower.import_xlsx, db, w.hr, v2, b"not excel").status_code == 422


# ─────────────────────────────────────────────── the MCP tool

def test_mcp_tool_and_title(monkeypatch):
    from app.mcp import manpower_tools as mt
    from app.mcp.policy import policy_of
    from app.mcp.titles import title_of
    calls = []

    class Fake:
        async def headcount_plan(self, token, params):
            calls.append(params)
            return {"plan": {"entity": "Shreeji", "fy_label": "2026-27", "version": 2},
                    "vs_actual": {"month": "May 2026", "total": {"planned": 6, "active": 5, "open_requisitions": 1,
                                                                  "accepted_offers": 1, "budget_used_pct": 12.5}}}
    monkeypatch.setattr(mt, "client", Fake())
    monkeypatch.setattr(mt, "_token", lambda ctx: "t")
    r = asyncio.run(mt.get_headcount_plan(None, entity_id=1))
    assert r["message"].startswith("Shreeji FY 2026-27 v2 (May 2026): planned 6, active 5") and "12.5%" in r["message"]
    assert calls[-1] == {"entity_id": 1, "day": None, "by": "department"}
    assert asyncio.run(mt.get_headcount_plan(None, by="nope"))["status"] == "ERROR"
    assert policy_of("get_headcount_plan") == "read" and title_of("get_headcount_plan", "hi") == "हेडकाउंट योजना"
    from app.ai import agent
    assert "get_headcount_plan" not in agent.EMPLOYEE_TOOLS | agent.MANAGER_EXTRA


# ─────────────────────────────────────────────── routes

def test_routes_approver_access_and_pay_hidden(db, w):
    from app.routers import manpower as rt
    manpower.save_settings(db, {"levels": [{"name": "Department head", "who": "department_head"}]})
    p = manpower.plan_create(db, w.hr, {"entity_id": w.ind.id, "fy_start": 2026, "lines": [welder_line(w)]})
    assert err(rt.get_plan, p.id, db=db, user=w.boss).status_code == 404                # not submitted yet
    rt.act_plan(p.id, "submit", None, db=db, user=w.hr)
    assert rt.get_plan(p.id, db=db, user=w.boss)["can_decide"] is True
    assert err(rt.get_plan, p.id, db=db, user=w.fin).status_code == 404
    assert err(rt.act_plan, p.id, "revise", None, db=db, user=w.boss).status_code == 403
    out = rt.act_plan(p.id, "approve", None, db=db, user=w.boss)
    assert out["status"] == "approved" and out["locked"]
    assert rt.get_plan(p.id, db=db, user=w.boss)["status"] == "approved"                # decided before
    w.hr2.hr_role = "assistant"
    db.commit()
    va = rt.vs_actual(p.id, NEED, "department", db=db, user=w.hr2)
    assert va["cost_hidden"] and va["total"]["actual_cost"] is None
    assert rt.vs_actual(p.id, NEED, "department", db=db, user=w.hr)["total"]["actual_cost"] == 0
    cur = rt.current(w.ind.id, NEED, "entity", db=db, user=w.hr)
    assert cur["plan"]["id"] == p.id and len(cur["vs_actual"]["rows"]) == 1
    assert rt.current(w.ind.id, date(2027, 6, 1), "entity", db=db, user=w.hr)["plan"] is None


def test_excel_numbers_never_break_the_import(db, w):
    """Tester's round 3: "inf" in a month crashed the import (500); a fraction was cut silently; a sheet
    formatted down to the last row was read to the end."""
    from openpyxl import Workbook
    import io
    p = approved_plan(db, w, [welder_line(w)])
    v2 = manpower.plan_revise(db, w.hr, p)
    head = ["Department", "Site", "Designation", *[f"M{i}" for i in range(12)], "CTC a month per head", "Note"]

    def sheet(*rows, blank_after=0):
        wb = Workbook()
        ws = wb.active
        ws.title = "Plan"
        ws.append(head)
        for r in rows:
            ws.append(r)
        if blank_after:
            ws.cell(row=blank_after, column=1).number_format = "0"      # formatted, empty
            ws.cell(row=blank_after + 1, column=1, value=w.qa.name)    # far below the gap: not read
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    for bad in ("inf", "1e309", "nan", "-inf"):
        e = err(manpower.import_xlsx, db, w.hr, v2, sheet([w.qa.name, "", "", bad, *[1] * 11, 100, ""]))
        assert e.status_code == 422 and e.detail[0]["msg"] == f'Row 2, M0: "{bad}" is not a number', bad
    e = err(manpower.import_xlsx, db, w.hr, v2, sheet([w.qa.name, "", "", 1.5, *[1] * 11, 100, ""]))
    assert e.detail[0]["msg"] == "Row 2, M0: people are whole numbers, not 1.5"
    e = err(manpower.import_xlsx, db, w.hr, v2, sheet([w.qa.name, "", "", *[1] * 12, "inf", ""]))
    assert e.detail[0]["msg"] == 'Row 2, CTC a month per head: "inf" is not a number'
    e = err(manpower.import_xlsx, db, w.hr, v2, sheet([w.qa.name, "", "", *[1] * 12, 9, ""], [w.qa.name, "", "", -1, *[1] * 11, 9, ""]))
    assert e.detail[0]["msg"].startswith("Row 3: ") and e.detail[0]["loc"] == ["body", "file"]   # the sheet's row
    ok = sheet([w.qa.name, "", "", "2", *[3] * 11, "25,000", ""], blank_after=600)
    v2.updated_at = datetime(2020, 1, 1)
    assert manpower.import_xlsx(db, w.hr, v2, ok) == {"lines": 1}
    assert v2.lines[0].headcount[0] == 2 and v2.lines[0].ctc_monthly == 25000
    assert v2.updated_at.year > 2020                                   # the page reloads the lines on this


def test_the_import_address_reaches_the_import(db):
    """2026-12-08: /plans/7/import was taken by /plans/{pid}/{action}, which read the Excel file as JSON (500)."""
    from starlette.routing import Match
    from app.routers.manpower import router
    path = router.prefix + "/plans/7/import"
    scope = {"type": "http", "method": "POST", "path": path, "root_path": ""}
    first = next(r for r in router.routes if r.matches(scope)[0] == Match.FULL)
    assert first.endpoint.__name__ == "import_plan"


# ─────────────────────────────────────────────── 48 B1: the managers above, the business head, HR last

def test_the_managers_above_see_comment_and_recommend(db, w):
    from app.routers import recruit as R
    cto = make_employee(db, "Cto", role="manager")
    other = make_employee(db, "Other", role="manager")
    lead = make_employee(db, "Lead", role="manager")
    w.boss.reporting_manager_id, lead.reporting_manager_id = cto.id, w.boss.id
    db.commit()
    r = req(db, w, lead)
    seen = lambda who: [x["id"] for x in R.list_requisitions(None, False, db, who)]  # noqa: E731
    assert seen(cto) == seen(w.boss) == seen(lead) == [r.id] and seen(other) == []
    assert err(R.get_requisition, r.id, db, other).status_code == 404
    view = R.get_requisition(r.id, db, cto)
    assert view["can_decide"] is False and view["can_recommend"] is True
    for action in ("approve", "reject", "cancel"):
        assert err(R.act_requisition, r.id, action, None, db, cto).status_code == 403
    say = lambda who, **kw: R.comment_requisition(r.id, R.ReqCommentIn(**kw), db, who)  # noqa: E731
    assert err(say, w.boss, kind="not_recommend").status_code == 422
    say(w.boss, kind="comment", text="Two lines start in June")
    out = say(cto, kind="recommend")["comments"]
    assert [(c["by"], c["kind"]) for c in out] == [("Boss", "comment"), ("Cto", "recommend")] and r.status == "pending"
    assert err(say, lead, kind="recommend").status_code == 409                           # their own
    assert R.get_requisition(r.id, db, w.hr)["can_decide"] is True
    draft = vac_svc.requisition_save(db, lead, {"location_id": w.ho.id, "designation": "Fitter",
                                                "job_description": "Fits parts."})
    assert draft.id not in seen(cto)                                                     # not sent yet


def test_a_company_may_ask_the_business_head_on_every_requisition(db, w):
    manpower.save_settings(db, {"over_plan": {"name": "Business Head", "who": "people", "people": [w.fin.id]},
                                "every_requisition": True})
    r = req(db, w, w.boss)
    assert not r.over_plan_by and vac_svc.requisition_view(db, r)["waiting_for"] == "Business Head"
    assert err(vac_svc.requisition_act, db, w.hr, r, "approve").status_code == 403
    vac_svc.requisition_act(db, w.fin, r, "approve")
    assert r.status == "pending"
    vac_svc.requisition_act(db, w.hr, r, "approve")
    assert r.status == "approved" and r.decided_by == w.hr.id
