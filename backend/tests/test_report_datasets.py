"""Roadmap 35 A: the report builder's other datasets (report_datasets.py) and the report library
(report_library.py): every dataset runs on SQLite with a row and the person columns, pay datasets stay HR's,
sensitive fields are masked, salary lines add up, the PostgreSQL SQL compiles, every library template validates
and runs.

    pytest tests/test_report_datasets.py -q
"""
from datetime import date, datetime, time

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.models import exit as exit_m
from app.models import gate as gate_m
from app.models import learning as learn_m
from app.models import recruit as rec_m
from app.models.advance import SalaryAdvance
from app.models.candidate import Candidate, Offer
from app.models.compliance import EmployeeLoan, EmployeeStatutory, FinalSettlement, LoanRecovery
from app.models.field import FieldPlace, FieldVisit
from app.models.journey import Journey, JourneyTask
from app.models.location import Location
from app.models.org import EmployeeIdDocument, HRScope, LegalEntity, OvertimeApproval
from app.models.payroll import PayrollRecord
from app.models.shift import Shift, ShiftAssignment
from app.models.timesheet import AttendanceCorrection, TimesheetSignoff
from app.models.workforce import EmploymentEvent                # §78
from app.services import report_builder as rb
from app.services import report_datasets as rd
from app.services.report_library import CATEGORIES, LIBRARY

from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_report_builder import TODAY, as_dicts, col, fake_fs, person, run, sample  # noqa: F401

pytestmark = pytest.mark.unit

NEW = ("overtime", "timesheets", "attendance_corrections", "field_visits", "hiring", "candidates", "requisitions",
       "exits", "learning", "gate", "visitors", "material_passes", "loans", "salary_advances", "salary_lines",
       "statutory", "onboarding_tasks", "documents", "shifts", "people_dates")
NEW += ("movements",)                                  # §78
PAY = ("loans", "salary_advances", "salary_lines", "statutory")
GROSS = 18100.0          # Ravi's October: 10000 + 4000 + 500 + 3000 + 200 + 300 + 100
NET = 15839.25           # gross - 2710.75 deductions + 450 reimbursed


def more(db, s):
    """A row (or two) for every new dataset, on top of test_report_builder.sample."""
    oct5 = date(2026, 10, 5)
    db.add_all([
        OvertimeApproval(employee_id=s.ravi.id, date=oct5, hours=1.5, status="approved", requested_by=s.ravi.id,
                         decided_by=s.boss.id, decided_at=datetime(2026, 10, 4, 18)),
        OvertimeApproval(employee_id=s.sita.id, date=date(2026, 11, 20), hours=2, status="pending",
                         requested_by=s.boss.id),
        TimesheetSignoff(employee_id=s.ravi.id, year=2026, month=10, signed_by=s.boss.id),
        AttendanceCorrection(employee_id=s.sita.id, date=date(2026, 10, 6), login_time=time(9, 5),
                             logout_time=time(18, 0), reason="Forgot to punch", status="pending"),
    ])
    place = FieldPlace(name="Acme Stores", latitude=19.0, longitude=72.8, radius_m=100)
    db.add(place)
    db.flush()
    db.add(FieldVisit(employee_id=s.amir.id, place_id=place.id, place_name="Acme Stores", day=date(2026, 11, 16),
                      status="done", started_at=datetime(2026, 11, 16, 5), ended_at=datetime(2026, 11, 16, 6, 30),
                      distance_m=250))
    # hiring: one vacancy with a hiring manager, one without (Plant 2)
    req = rec_m.Requisition(number="RQ-0001", entity_id=s.india.id, location_id=s.office.id, designation="Fitter",
                            headcount=2, status="approved", raised_by=s.boss.id, needed_by=date(2026, 11, 1))
    db.add(req)
    db.flush()
    v1 = rec_m.Vacancy(code="V-0001", requisition_id=req.id, entity_id=s.india.id, location_id=s.office.id,
                       designation="Fitter", title="Fitter (day shift)", status="open", hiring_manager_id=s.boss.id,
                       recruiter_id=s.hr.id)
    v2 = rec_m.Vacancy(code="V-0002", entity_id=s.india.id, location_id=s.plant.id, designation="Helper",
                       title="Helper", status="open")
    db.add_all([v1, v2])
    db.flush()
    a1 = rec_m.Applicant(entity_id=s.india.id, name="Kiran", phone="+919800000099", expected_pay=18000)
    a2 = rec_m.Applicant(entity_id=s.india.id, name="Lata", phone="+919800000098")
    db.add_all([a1, a2])
    db.flush()
    db.add_all([rec_m.Application(applicant_id=a1.id, vacancy_id=v1.id, entity_id=s.india.id, stage="interview",
                                  source="walk_in", score=80, applied_at=datetime(2026, 11, 1),
                                  stage_at=datetime(2026, 11, 2)),
                rec_m.Application(applicant_id=a2.id, vacancy_id=v2.id, entity_id=s.india.id, stage="applied",
                                  source="careers", applied_at=datetime(2026, 11, 10),
                                  stage_at=datetime(2026, 11, 10))])
    cand = Candidate(name="Mohan", phone="+919800000097", location_id=s.office.id, designation="Fitter",
                     joining_date=date(2026, 12, 1), reporting_manager_id=s.boss.id, status="offered",
                     monthly_salary=21000)
    db.add(cand)
    db.flush()
    db.add(Offer(candidate_id=cand.id, html="<p>offer</p>", html_sha256="0" * 64, terms={}, status="sent",
                 expires_at=datetime(2026, 11, 30)))
    # an exit with its F&F
    ff = FinalSettlement(employee_id=s.amir.id, last_working_day=date(2026, 11, 30), total=41000, currency="INR",
                         status="draft")
    db.add(ff)
    db.flush()
    db.add(exit_m.ExitCase(employee_id=s.amir.id, kind="resignation", reason_code="better_pay", status="approved",
                           notice_days=30, last_day=date(2026, 11, 30), shortfall_days=5, settlement_id=ff.id,
                           created_at=datetime(2026, 11, 5)))
    course = learn_m.Course(title="Fire safety", category="safety", required_before_work=True)
    db.add(course)
    db.flush()
    db.add(learn_m.CourseAssignment(employee_id=s.ravi.id, course_id=course.id, status="assigned",
                                    due_on=date(2026, 11, 10)))
    db.add(gate_m.GatePass(employee_id=s.sita.id, location_id=s.office.id, day=date(2026, 11, 16), kind="personal",
                           out_time=time(13, 0), back_time=time(14, 0), status="back", approver_id=s.boss.id,
                           out_at=datetime(2026, 11, 16, 7, 30), in_at=datetime(2026, 11, 16, 8, 40), minutes=70,
                           over_allowance=True))
    db.add_all([gate_m.Visitor(location_id=s.office.id, name="Mr Rao", company="Acme", host_id=s.ravi.id,
                               status="out", in_at=datetime(2026, 11, 16, 5), out_at=datetime(2026, 11, 16, 6)),
                gate_m.Visitor(location_id=s.plant.id, name="Courier", status="waiting")])
    mp = gate_m.MaterialPass(number="MP-0001", location_id=s.office.id, kind="returnable", purpose="Repair",
                             party="Fixit", requested_by=s.boss.id, status="out", expected_back=date(2026, 11, 10))
    db.add(mp)
    db.flush()
    db.add(gate_m.MaterialItem(pass_id=mp.id, description="Motor"))
    loan = EmployeeLoan(employee_id=s.ravi.id, kind="loan", amount=12000, instalment=1000, start_year=2026,
                        start_month=8, status="active")
    db.add(loan)
    db.flush()
    db.add_all([LoanRecovery(loan_id=loan.id, employee_id=s.ravi.id, year=2026, month=m, amount=1000)
                for m in (8, 9, 10)])
    db.add(SalaryAdvance(employee_id=s.sita.id, year=2026, month=11, amount=5000, status="requested"))
    # Ravi's October payslip: every kind of line (sample's plain record for him is replaced)
    rec = db.query(PayrollRecord).filter_by(employee_id=s.ravi.id, month=10).one()
    for k, v in dict(basic_salary=10000, hra=4000, overtime_pay=500, bonus=0, gross_salary=GROSS,
                     earning_items=[{"code": "special", "label": "Special allowance", "amount": 3000}],
                     input_items=[{"id": 1, "kind": "incentive", "label": "Night incentive", "amount": 200}],
                     arrears_items=[{"label": "Arrears for August", "amount": 300, "months": 1}], arrears=300,
                     production_items=[{"code": "P1", "name": "Widget", "good": 10, "rejected": 0, "pay": 100}],
                     production_pay=100, allowance_items=None,
                     employee_pf=1200, esi=135.75, tds=0, professional_tax=200, lwf_employee=25, loan_recovery=1000,
                     deduction_items=[{"kind": "canteen", "label": "Canteen", "amount": 150}], deductions=150,
                     employer_pf=1200, employer_esi=588.25, lwf_employer=75,
                     employer_items=[{"code": "employer_pf", "label": "Employer PF", "amount": 1200},
                                     {"code": "gratuity", "label": "Gratuity", "amount": 480}],
                     reimbursement=450, reimbursement_items=[{"claim_id": 1, "label": "Taxi", "amount": 450}],
                     net_salary=NET, pf_wages=10000, esi_wages=GROSS).items():
        setattr(rec, k, v)
    db.add(EmployeeStatutory(employee_id=s.ravi.id, uan="100200300400", esic_ip="3100000001"))
    j1 = Journey(kind="onboarding", template_name="Shop floor onboarding", employee_id=s.ravi.id,
                 anchor_date=date(2026, 11, 3))
    j2 = Journey(kind="preboarding", template_name="Pre-boarding", candidate_id=cand.id, anchor_date=date(2026, 12, 1))
    db.add_all([j1, j2])
    db.flush()
    db.add_all([JourneyTask(journey_id=j1.id, title="Issue safety shoes", owner="stores", type="issue_ppe",
                            due_date=date(2026, 11, 3), status="open", assignee_id=s.boss.id),
                JourneyTask(journey_id=j2.id, title="Upload documents", owner="candidate", type="upload",
                            due_date=date(2026, 11, 25), status="open")])
    db.add_all([EmployeeIdDocument(employee_id=s.sita.id, kind="passport", number="P1234567",
                                   expiry_date=date(2026, 12, 1)),
                EmployeeIdDocument(employee_id=s.amir.id, kind="work_permit", number="WP99",
                                   expiry_date=date(2026, 10, 1))])
    general = db.query(Shift).filter_by(name="General").one()
    db.add(ShiftAssignment(employee_id=s.sita.id, shift_id=general.id, start_date=date(2026, 11, 1)))
    db.add_all([EmploymentEvent(employee_id=s.ravi.id, effective_date=date(2026, 11, 3), kind="hire", source="hire",
                                after={"employed": True, "department": "Assembly", "location_id": s.office.id}),   # §78
                EmploymentEvent(employee_id=s.amir.id, effective_date=date(2026, 12, 1), kind="leave", source="exit",
                                after={"employed": False}, before={"employed": True})])
    db.commit()
    return s


@pytest.fixture
def s(db):
    return more(db, sample(db))


# ─────────────────────────────────────────────────────────────── the catalogue

def test_the_new_datasets_are_in_the_catalogue():
    assert set(NEW) <= set(rb.CATALOGUE)
    for key in NEW:
        ds = rb.CATALOGUE[key]
        assert set(ds.default_fields) <= set(ds.by_key) and ds.description.count(". ") <= 1, key
        assert all(x["field"] in ds.by_key for x in ds.default_sort), key
        for f in ds.fields:
            assert f.type in rb.TYPES and not (f.options and f.dynamic), (key, f.key)
            assert f.sensitive is None or f.sensitive in ("monthly_salary", "phone", "uan", "esic_ip", "pan",
                                                          "id_number", "date_of_birth"), (key, f.key)
        for common in ("employee_name", "employee_code", "department", "site", "entity", "manager"):
            assert common in ds.by_key, (key, common)
        if ds.outer:
            assert ds.unowned is not None, key
    for key in PAY:
        ds = rb.CATALOGUE[key]
        assert ds.area == "pay" and ds.hr_only, key
        assert all(f.sensitive == "monthly_salary" for f in ds.fields if f.type == "number" and f.group != "Person"
                   and f.key not in ("year", "month")), key


@pytest.mark.parametrize("key", NEW)
def test_each_dataset_runs_with_a_row_and_the_person(db, s, key):
    ds = rb.CATALOGUE[key]
    res = run(db, s.hr, {"dataset": key, "fields": ds.default_fields + ["employee_name", "department"]},
              preview=True)
    assert res.total >= 1 and res.rows, key
    names = [n for n in col(res, "employee_name") if n]
    assert names, key                                         # the person columns are filled
    every = run(db, s.hr, {"dataset": key, "fields": [f.key for f in ds.fields][:rb.MAX_FIELDS]}, preview=True)
    assert every.total == res.total
    grouped = run(db, s.hr, {"dataset": key, "group_by": [{"field": "department"}],
                             "aggregates": [{"fn": "count"}]})
    assert sum(r[-1] for r in grouped.rows) == res.total


@pytest.mark.parametrize("key", NEW)
def test_each_dataset_runs_on_an_empty_database(db, key):
    hr = person(db, "Hema", "admin")
    res = run(db, hr, {"dataset": key, "fields": rb.CATALOGUE[key].default_fields}, preview=True)
    if key == "movements":                                           # §78: HR's own hire, when the history records it
        assert res.total == db.query(EmploymentEvent).count()
        return
    assert res.total == (1 if key == "people_dates" else 0)          # people_dates: HR herself


def test_postgresql_sql_compiles_for_every_dataset(db, s):
    ctx = rb.Ctx(db, TODAY)
    ctx.dialect = "postgresql"
    aud = rb.audience(db, s.hr)
    for key in NEW:
        ds = rb.CATALOGUE[key]
        stmt = rb._base(ctx, ds, aud, [f.expr(ctx).label(f"c{i}") for i, f in enumerate(ds.fields)], [], "all")
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        assert "json_each" not in sql and "julianday" not in sql and "strftime" not in sql, key
    lines = str(select(rd.SalaryLine.amount).compile(dialect=postgresql.dialect()))
    assert lines.count("json_array_elements(CASE WHEN json_typeof(") == len(rd.ITEM_LINES)


# ─────────────────────────────────────────────────────────────── values

def test_salary_lines_add_up(db, s):
    d = {"dataset": "salary_lines", "fields": ["kind", "component_code", "component", "amount"],
         "filters": [{"field": "employee_name", "op": "eq", "value": "Ravi"},
                     {"field": "pay_month", "op": "relative", "value": "last_month"}],
         "sort": [{"field": "kind", "dir": "asc"}, {"field": "component_code", "dir": "asc"}]}
    rows = [(r["kind"], r["component_code"], r["component"], r["amount"]) for r in as_dicts(run(db, s.hr, d))]
    assert ("earning", "special", "Special allowance", 3000.0) in rows
    assert ("earning", "incentive", "Night incentive", 200.0) in rows
    assert ("earning", "P1", "Widget", 100.0) in rows
    assert ("arrears", "arrears", "Arrears for August", 300.0) in rows
    assert ("deduction", "canteen", "Canteen", 150.0) in rows
    assert ("employer", "gratuity", "Gratuity", 480.0) in rows
    assert ("reimbursement", "reimbursement", "Taxi", 450.0) in rows
    assert not any(code == "bonus" for _, code, _, _ in rows)                  # zero: no line
    assert sum(1 for k, c, _, _ in rows if c == "employer_pf") == 1          # not twice (fixed and the item)
    assert len(rows) == 18
    totals = as_dicts(run(db, s.hr, {**d, "fields": [], "group_by": [{"field": "kind"}],
                                     "aggregates": [{"fn": "sum", "field": "amount"}],
                                     "sort": [{"field": "kind", "dir": "asc"}]}))
    by = {r["kind"]: r["sum__amount"] for r in totals}
    assert by["earning"] + by["arrears"] == GROSS
    assert round(GROSS - by["deduction"] + by["reimbursement"], 2) == NET
    assert by["employer"] == 1200 + 588.25 + 75 + 480
    # a plain record (no items, sample's) gives its fixed lines only
    sita = as_dicts(run(db, s.hr, {**d, "filters": [{"field": "employee_name", "op": "eq", "value": "Sita"}]}))
    assert [(r["component_code"], r["amount"]) for r in sita] == [("basic", 15000.0)]


def test_values_of_the_new_datasets(db, s):
    def one(key, fields, flt=None):
        return as_dicts(run(db, s.hr, {"dataset": key, "fields": fields, "filters": flt or []}))

    ot = one("overtime", ["employee_name", "status", "approved_hours", "worked_ot_hours", "asked_by_person",
                          "decided_by"], [{"field": "status", "op": "in", "value": ["approved"]}])
    assert ot == [{"employee_name": "Ravi", "status": "approved", "approved_hours": 1.5, "worked_ot_hours": 1.0,
                   "asked_by_person": True, "decided_by": "Bala"}]
    assert one("attendance_corrections", ["check_in", "check_out"]) == [{"check_in": "09:05", "check_out": "18:00"}]
    assert one("field_visits", ["minutes", "outside_radius"]) == [{"minutes": 90, "outside_radius": True}]
    apps = {r["applicant"]: r for r in one("hiring", ["applicant", "employee_name", "vacancy_site", "recruiter",
                                                       "days_in_stage", "open"])}
    assert apps["Kiran"]["employee_name"] == "Bala" and apps["Kiran"]["recruiter"] == "Hema"
    assert apps["Kiran"]["days_in_stage"] == 14 and apps["Kiran"]["open"] is True
    assert apps["Lata"]["employee_name"] is None and apps["Lata"]["vacancy_site"] == "Plant 2"
    assert one("candidates", ["candidate", "offer_status", "employee_name"]) == [
        {"candidate": "Mohan", "offer_status": "sent", "employee_name": "Bala"}]
    assert one("requisitions", ["number", "late"]) == [{"number": "RQ-0001", "late": True}]
    assert one("exits", ["employee_name", "ff_amount", "ff_done", "open"]) == [
        {"employee_name": "Amir", "ff_amount": 41000.0, "ff_done": False, "open": True}]
    assert one("learning", ["course", "overdue"]) == [{"course": "Fire safety", "overdue": True}]
    assert one("gate", ["planned_out", "minutes_out", "approver", "gate_site"]) == [
        {"planned_out": "13:00", "minutes_out": 70, "approver": "Bala", "gate_site": "Head Office"}]
    vis = {r["visitor"]: r for r in one("visitors", ["visitor", "employee_name", "minutes_inside", "came_in"])}
    assert vis["Mr Rao"] == {"visitor": "Mr Rao", "employee_name": "Ravi", "minutes_inside": 60, "came_in": True}
    assert vis["Courier"]["employee_name"] is None
    assert one("material_passes", ["items", "overdue"]) == [{"items": 1, "overdue": True}]
    assert one("loans", ["recovered", "balance", "instalments_left"]) == [
        {"recovered": 3000.0, "balance": 9000.0, "instalments_left": 9.0}]
    st = one("statutory", ["employee_name", "uan", "pf_wages", "esi_wages", "employee_total", "employer_total"],
             [{"field": "employee_name", "op": "eq", "value": "Ravi"},
              {"field": "pay_month", "op": "relative", "value": "last_month"}])
    assert st == [{"employee_name": "Ravi", "uan": "100200300400", "pf_wages": 10000.0, "esi_wages": GROSS,
                   "employee_total": 1560.75, "employer_total": 1863.25}]
    tasks = {r["task"]: r for r in one("onboarding_tasks", ["task", "joiner", "employee_name", "overdue",
                                                             "days_overdue"])}
    assert tasks["Issue safety shoes"] == {"task": "Issue safety shoes", "joiner": "Ravi", "employee_name": "Ravi",
                                           "overdue": True, "days_overdue": 13}
    assert tasks["Upload documents"]["joiner"] == "Mohan" and tasks["Upload documents"]["employee_name"] is None
    docs = {r["kind"]: r for r in one("documents", ["kind", "number", "days_to_expiry", "expired", "work_permit"])}
    assert docs["passport"] == {"kind": "passport", "number": "P1234567", "days_to_expiry": 15, "expired": False,
                                "work_permit": False}
    assert docs["work_permit"]["expired"] is True and docs["work_permit"]["days_to_expiry"] == -46
    assert one("shifts", ["shift", "starts_at", "night", "current"]) == [
        {"shift": "General", "starts_at": "10:00", "night": False, "current": True}]
    dates = {r["employee_name"]: r for r in one("people_dates", ["employee_name", "next_birthday", "turning",
                                                                  "next_anniversary", "completing_years"])}
    assert dates["Ravi"] == {"employee_name": "Ravi", "next_birthday": date(2027, 5, 1), "turning": 37,
                             "next_anniversary": date(2027, 11, 3), "completing_years": 1}
    assert dates["Sita"]["next_anniversary"] == date(2027, 1, 1) and dates["Sita"]["completing_years"] == 7
    soon = one("people_dates", ["employee_name"], [{"field": "next_anniversary", "op": "relative",
                                                    "value": "next_30_days"}])
    assert soon == []


# ─────────────────────────────────────────────────────────────── who sees what

def test_pay_datasets_are_hr_only_and_need_the_pay_area(db, s, fake_fs):
    assistant = person(db, "Asha", "admin", hr_role="assistant")
    for key in PAY:
        ds = rb.CATALOGUE[key]
        assert rb.dataset_allowed(s.boss, ds, True) is not None
        with pytest.raises(HTTPException) as exc:
            run(db, assistant, {"dataset": key, "fields": ["employee_name"]})
        assert exc.value.status_code == 403
        r = rb.create_report(db, s.hr, name=f"Pay {key}", definition={"dataset": key, "fields": ["employee_name"]})
        rb.share_report(db, s.hr, r, [s.boss.id], False)
        with pytest.raises(HTTPException) as exc:
            run(db, s.boss, r.definition, report=r)
        assert exc.value.status_code == 403
    for key in ("hiring", "candidates", "requisitions"):
        assert rb.dataset_allowed(s.boss, rb.CATALOGUE[key], True) is not None


def test_sensitive_fields_are_masked_and_cant_be_summed(db, s, fake_fs):
    assistant = person(db, "Asha", "admin", hr_role="assistant")
    ex = as_dicts(run(db, assistant, {"dataset": "exits", "fields": ["employee_name", "ff_amount"]}))
    assert ex == [{"employee_name": "Amir", "ff_amount": "MASKED"}]
    docs = col(run(db, assistant, {"dataset": "documents", "fields": ["number"]}), "number")
    assert docs == ["MASKED", "MASKED"]
    apps = col(run(db, assistant, {"dataset": "hiring", "fields": ["applicant_phone"]}), "applicant_phone")
    assert apps == ["MASKED", "MASKED"]                     # with or without a hiring manager
    with pytest.raises(HTTPException) as exc:
        run(db, assistant, {"dataset": "exits", "aggregates": [{"fn": "sum", "field": "ff_amount"}]})
    assert exc.value.status_code == 422
    assert run(db, s.hr, {"dataset": "exits", "aggregates": [{"fn": "sum", "field": "ff_amount"}]}).rows == [[41000.0]]
    # a manager's team run of a shared report: their team's rows, the amounts masked
    r = rb.create_report(db, s.hr, name="Team visitors", definition={
        "dataset": "visitors", "fields": ["visitor", "employee_name", "visitor_phone"]})
    rb.share_report(db, s.hr, r, [s.boss.id], False)
    assert col(run(db, s.boss, r.definition, report=r), "visitor") == ["Mr Rao"]


def test_a_scoped_hr_sees_unowned_rows_at_their_sites(db, s):
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add(uae)
    db.flush()
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    db.flush()
    layla = person(db, "Layla", "admin", location_id=dubai.id)
    db.add(HRScope(employee_id=layla.id, entity_id=uae.id))
    db.add(gate_m.Visitor(location_id=dubai.id, name="Inspector", status="waiting"))
    db.commit()
    assert col(run(db, layla, {"dataset": "visitors", "fields": ["visitor"]}), "visitor") == ["Inspector"]
    assert run(db, layla, {"dataset": "hiring", "fields": ["applicant"]}).total == 0
    assert run(db, layla, {"dataset": "onboarding_tasks", "fields": ["task"]}).total == 0
    assert sorted(col(run(db, s.hr, {"dataset": "visitors", "fields": ["visitor"]}), "visitor")) == [
        "Courier", "Inspector", "Mr Rao"]


# ─────────────────────────────────────────────────────────────── the library

def test_the_library_is_valid():
    keys = [x["key"] for x in LIBRARY]
    assert len(keys) == len(set(keys)) >= 100
    assert not set(keys) & set(rb.TEMPLATE_BY_KEY)
    assert {x["category"] for x in LIBRARY} == set(CATEGORIES)
    for x in LIBRARY:
        assert x["key"].isidentifier() and x["key"] == x["key"].lower(), x["key"]
        assert x["name"] and x["description"].endswith(".") and x["description"].count(". ") == 0, x["key"]
        assert x["category"] in CATEGORIES and x["kind"] in ("template", "link"), x["key"]
        if x["kind"] == "link":
            assert x["link"].startswith("/") and "definition" not in x, x["key"]
        else:
            rb.validate(x["definition"])
    per = {c: sum(1 for x in LIBRARY if x["category"] == c and x["kind"] == "template") for c in CATEGORIES}
    assert min(per.values()) >= 3, per


def test_every_library_template_runs(db, s):
    for x in LIBRARY:
        if x["kind"] == "template":
            res = run(db, s.hr, x["definition"], preview=True)
            assert res.total >= 0 and res.columns, x["key"]


def test_some_library_reports_on_the_sample(db, s):
    lib = {x["key"]: x["definition"] for x in LIBRARY if x["kind"] == "template"}
    t = lambda key: as_dicts(run(db, s.hr, lib[key]))  # noqa: E731
    assert [r["employee_name"] for r in t("courses_overdue")] == ["Ravi"]
    assert [r["employee_name"] for r in t("documents_expiring_next_30_days")] == ["Sita"]
    assert [r["employee_name"] for r in t("documents_expired")] == ["Amir"]
    assert [r["employee_name"] for r in t("people_on_notice")] == ["Amir"]
    assert [(r["employee_name"], r["lop_days"]) for r in t("lop_report")] == []
    assert t("pf_register_last_month") == [{"employee_code": "E001", "employee_name": "Ravi", "uan": "100200300400",
                                            "pf_wages": 10000.0, "employee_pf": 1200.0, "employer_pf": 1200.0}]
    assert [r["number"] for r in t("material_overdue")] == ["MP-0001"]
    assert [r["applicant"] for r in t("stuck_applications")] == ["Kiran"]
