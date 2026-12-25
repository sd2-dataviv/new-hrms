"""QA sweep (people and organisation): scope, self-decisions, pay, 422s instead of 500s, dates, masters.

    pytest tests/test_sweep_people.py -v
"""
import hashlib
import json
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.candidate import Candidate
from app.models.custom_field import CustomField
from app.models.department import Department, Team
from app.models.document import Document
from app.models.employee import Employee
from app.models.exit import ExitCase
from app.models.imports import ImportBatch
from app.models.journey import Journey, JourneyOwner, JourneyTask
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import Division, EmployeeIdDocument, HRScope, LegalEntity
from app.models.preboarding import CandidateFile
from app.routers import departments as dept_router
from app.routers import documents as docs_router
from app.routers import employees as emp_router
from app.routers import imports as imports_router
from app.routers import internships as intern_router
from app.routers import journeys as journeys_router
from app.routers import locations as loc_router
from app.routers import org as org_router
from app.routers import preboarding as pre_router
from app.schemas.employee import EmployeeUpdate
from app.services import (bulk_import, custom_fields, department_service, exits, internship, job_changes, org_scope,
                          privacy, probation, profile_changes, vault)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def raises(fn, *a, **kw) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


def field_of(e: HTTPException) -> str:
    return e.detail[0]["loc"][-1]


def companies(db):  # noqa: F811
    """India (default, Head Office) and UAE (Jebel Ali); Group HR, a UAE-only HR Head, an India-only one."""
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    office = db.query(Location).filter(Location.is_default == True).one()  # noqa: E712
    office.entity_id = india.id
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    db.commit()
    group = make_employee(db, "Group", role="admin")
    layla = make_employee(db, "Layla", role="admin")
    layla.location_id = dubai.id
    priya = make_employee(db, "Priya", role="admin")
    priya.location_id = office.id
    db.add_all([HRScope(employee_id=layla.id, entity_id=uae.id), HRScope(employee_id=priya.id, entity_id=india.id)])
    db.commit()
    return india, uae, office, dubai, group, layla, priya


# ─────────────────────────────────────────────────────────────── 500s become field errors

def test_db_number_and_format_errors_are_422():
    from sqlalchemy.exc import DataError

    from app.core.errors import known_db_error

    class Orig(Exception):
        def __init__(self, code):
            super().__init__(code)
            self.pgcode = code
    assert known_db_error(DataError("UPDATE x", {}, Orig("22003")))[0] == 422      # integer out of range
    assert known_db_error(DataError("UPDATE x", {}, Orig("22P02")))[0] == 422      # NaN in a JSON value
    assert known_db_error(IndexError("list index out of range")) is None            # a real fault stays a 500


def test_custom_number_refuses_nan_and_infinity():
    f = CustomField(key="weight", label="Weight", type="number")
    for bad in ("nan", "NaN", "inf", "-Infinity", "1e400", "1e13"):
        with pytest.raises(ValueError):
            custom_fields.coerce(f, bad)
    assert custom_fields.coerce(f, "1,250") == 1250


def test_breach_people_count_is_capped(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    data = {"found_at": datetime.utcnow().isoformat(), "title": "Laptop lost", "description": "A laptop with payslips.",
            "people_count": 9_999_999_999}
    assert field_of(raises(privacy.save_breach, db, hr, data)) == "people_count"
    b = privacy.save_breach(db, hr, {**data, "people_count": 40})
    assert b.people_count == 40


def test_null_required_fields_are_field_errors(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    for k in ("is_active", "profile_complete", "name", "role", "employment_type"):
        e = raises(emp_router.update_employee, ravi.id, EmployeeUpdate(**{k: None}), db=db, current_user=hr)
        assert e.status_code == 422 and field_of(e) == k
    db.refresh(ravi)
    assert ravi.is_active is True


def test_payslip_needs_its_month(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    e = raises(docs_router.generate_document, docs_router.DocumentRequestIn(employee_id=ravi.id, document_type="payslip"),
               None, db, hr)
    assert e.status_code == 422 and field_of(e) == "month"
    with pytest.raises(ValidationError):
        docs_router.DocumentRequestIn(employee_id=ravi.id, document_type="payslip", month=13, year=2026)


def test_letter_salary_and_dates_are_checked():
    ok = docs_router.DocumentRequestIn(employee_id=1, document_type="appraisal_letter", revised_salary="85,000",
                                       effective_date=TODAY.isoformat())
    assert ok.revised_salary == "85000"
    for bad in ({"revised_salary": "abc"}, {"revised_salary": "99999999999"}, {"start_date": "next month"},
                {"last_working_day": "2099-01-01"}):
        with pytest.raises(ValidationError):
            docs_router.DocumentRequestIn(employee_id=1, document_type="appraisal_letter", **bad)
    # the app's own letters still pass display text
    assert docs_router.DocumentRequest(employee_id=1, document_type="x", start_date="09 October 2026").start_date


# ─────────────────────────────────────────────────────────────── who can see and do what

def test_import_batches_are_the_importers_or_group_hrs(db):  # noqa: F811
    india, uae, office, dubai, group, layla, priya = companies(db)
    b = ImportBatch(kind="employees", file_name="f.xlsx", status="done", created_by=priya.id)
    db.add(b)
    db.commit()
    assert [x["id"] for x in imports_router.batches(db, group)] == [b.id]
    assert [x["id"] for x in imports_router.batches(db, priya)] == [b.id]
    assert imports_router.batches(db, layla) == []
    assert raises(imports_router.batch, b.id, db, layla).status_code == 404
    assert raises(imports_router.credentials, b.id, None, db, layla).status_code == 404
    group.hr_role = "auditor"
    db.commit()
    assert raises(imports_router.credentials, b.id, None, db, group).status_code == 403


def test_candidate_files_follow_the_hr_scope(db):  # noqa: F811
    india, uae, office, dubai, group, layla, priya = companies(db)
    c = Candidate(name="Ravi Kumar", phone="+919800000001", location_id=office.id, designation="Welder",
                  joining_date=TODAY + timedelta(days=10))
    db.add(c)
    db.flush()
    f = CandidateFile(candidate_id=c.id, kind="id_proof", name="id.jpg", stored="x.jpg", content_type="image/jpeg",
                      size=10, sha256="0" * 64)
    db.add(f)
    db.commit()
    cid, fid, lid = c.id, f.id, layla.id
    db.expunge_all()
    layla = db.get(Employee, lid)
    org_scope.apply(db, layla)
    e = raises(pre_router.hr_file, cid, fid, None, db, layla)
    assert e.status_code == 404 and e.detail == "Joiner not found"           # refused before the file is read


def test_hr_assistant_cannot_delete_an_hr_account(db):  # noqa: F811
    boss = make_employee(db, "Boss", role="admin")
    helper = make_employee(db, "Helper", role="admin")
    helper.hr_role = "assistant"
    db.commit()
    assert raises(emp_router.delete_employee, boss.id, None, db, helper).status_code == 403
    assert db.get(Employee, boss.id) is not None


def test_hr_never_decides_their_own_probation(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    hr.join_date = datetime.combine(TODAY, time.min)
    db.commit()
    rows = probation.start(db, hr)
    decision = next(r for r in rows if r.kind == "decision")
    e = raises(probation.recommend, db, decision.id, hr, "confirm", None, None)
    assert e.status_code == 403 and e.detail == probation.SELF_DECISION
    checkin = next((r for r in rows if r.kind == "checkin"), None)
    if checkin is not None:
        assert raises(probation.submit_checkin, db, checkin.id, hr, {}, None, None).status_code == 403


def test_journey_owners_follow_the_hr_scope(db):  # noqa: F811
    india, uae, office, dubai, group, layla, priya = companies(db)
    it_india = make_employee(db, "Ajay")
    it_uae = make_employee(db, "Omar")
    db.add_all([JourneyOwner(owner="it", location_id=office.id, person_id=it_india.id),
                JourneyOwner(owner="it", location_id=None, person_id=it_india.id)])
    db.commit()
    org_scope.apply(db, layla)
    assert journeys_router.get_owners(db, layla) == []
    with pytest.raises(HTTPException) as e:
        journeys_router.put_owners([journeys_router.OwnerIn(owner="it", location_id=None, person_id=it_uae.id)],
                                   None, db, layla)
    assert e.value.status_code == 403
    journeys_router.put_owners([journeys_router.OwnerIn(owner="it", location_id=dubai.id, person_id=it_uae.id)],
                               None, db, layla)
    db.info.pop(org_scope.SCOPE_KEY, None)
    assert db.query(JourneyOwner).count() == 3                   # India's and the company-wide owner stay


def test_hr_notices_go_only_to_hr_covering_the_person(db):  # noqa: F811
    india, uae, office, dubai, group, layla, priya = companies(db)
    omar = make_employee(db, "Omar")
    omar.location_id = dubai.id
    db.commit()
    profile_changes.request(db, omar, "address", {"line": "Villa 12, Street 4", "city": "Dubai"}, None, None)
    told = {n.employee_id for n in db.query(Notification).filter(Notification.title == "Profile change to approve")}
    assert told == {group.id, layla.id}
    layla.hr_role = "assistant"                                  # bank details: HR with pay access only
    db.commit()
    assert layla.id not in org_scope.hr_covering(db, omar, area="pay")


def test_id_numbers_are_masked_without_the_personal_switch(db):  # noqa: F811
    from app.models.hr_access_role import HRAccessRole
    hr = make_employee(db, "Hr", role="admin")
    helper = make_employee(db, "Helper", role="admin")
    role = HRAccessRole(name="Front desk", areas={"people": "view"}, switches={})
    db.add(role)
    db.flush()
    helper.hr_access_role_id = role.id
    ravi = make_employee(db, "Ravi")
    db.add(EmployeeIdDocument(employee_id=ravi.id, kind="passport", number="Z1234567", status="verified"))
    db.commit()
    full, front = org_router.list_documents(ravi.id, db, hr)[0], org_router.list_documents(ravi.id, db, helper)[0]
    assert full["number"] != "Z1234567" and full["can_reveal"]          # §66 phase 6: masked, full HR may Show it
    assert front["number"] != "Z1234567" and not front["can_reveal"]


def test_task_evidence_is_for_hr_the_assignee_and_owners(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi, buddy, it = make_employee(db, "Ravi"), make_employee(db, "Buddy"), make_employee(db, "Ajay")
    j = Journey(employee_id=ravi.id, kind="onboarding", template_name="T", anchor_date=TODAY, buddy_id=buddy.id)
    db.add(j)
    db.flush()
    t = JourneyTask(journey_id=j.id, title="Laptop", owner="it", type="checkbox", due_date=TODAY, assignee_id=it.id)
    db.add(t)
    db.commit()
    assert journeys_router._sees_evidence(db, hr, t) and journeys_router._sees_evidence(db, it, t)
    assert not journeys_router._sees_evidence(db, buddy, t)


def test_full_and_final_total_hidden_without_pay_access(db):  # noqa: F811
    from app.models.compliance import FinalSettlement
    hr = make_employee(db, "Hr", role="admin")
    helper = make_employee(db, "Helper", role="admin")
    helper.hr_role = "assistant"
    ravi = make_employee(db, "Ravi")
    s = FinalSettlement(employee_id=ravi.id, last_working_day=TODAY, items=[], total=54321.0, currency="INR")
    db.add(s)
    db.flush()
    c = ExitCase(employee_id=ravi.id, kind="resignation", status="approved", settlement_id=s.id)
    db.add(c)
    db.commit()
    assert exits.view(db, c, hr)["settlement_summary"]["total"] == 54321.0
    assert exits.view(db, c, helper)["settlement_summary"]["total"] is None


def test_record_version_is_keyed():
    a = {"id": 7, "name": "Ravi", "monthly_salary": 30000}
    b = {**a, "monthly_salary": 30001}
    va, vb = emp_router.record_version(a), emp_router.record_version(b)
    assert va != vb and va == emp_router.record_version(dict(a))
    plain = hashlib.sha256(json.dumps(a, sort_keys=True, default=str).encode()).hexdigest()[:16]
    assert va != plain                                          # can't be matched by trying salaries without the key


# ─────────────────────────────────────────────────────────────── pay

def test_a_blank_stipend_keeps_pay_and_zero_is_unpaid(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    asha = make_employee(db, "Asha")
    asha.employment_type, asha.pay_basis, asha.monthly_salary = "part_time", "monthly", 20000
    ravi = make_employee(db, "Ravi")
    ravi.employment_type, ravi.pay_basis, ravi.monthly_salary = "contract", "monthly", 15000
    db.commit()
    internship.create(db, asha, end_date=TODAY + timedelta(days=60), by=hr)
    assert (asha.pay_basis, asha.monthly_salary) == ("monthly", 20000)
    internship.create(db, ravi, end_date=TODAY + timedelta(days=60), stipend=0, by=hr)
    assert (ravi.pay_basis, ravi.monthly_salary) == ("unpaid", 0.0)


def test_setting_a_stipend_needs_pay_access(db):  # noqa: F811
    helper = make_employee(db, "Helper", role="admin")
    helper.hr_role = "assistant"
    asha = make_employee(db, "Asha")
    asha.employment_type = "intern"
    db.commit()
    body = intern_router.StartIn(employee_id=asha.id, end_date=TODAY + timedelta(days=30), stipend=9000)
    assert raises(intern_router.start, body, None, db, helper).status_code == 403


def test_job_change_salary_cap_department_and_status(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary = 30000
    db.add(Department(name="Paint", is_active=False))
    db.commit()
    assert field_of(raises(job_changes.clean_after, db, ravi, {"monthly_salary": 50_000_000}, "pay_change")) == "monthly_salary"
    assert field_of(raises(job_changes.clean_after, db, ravi, {"department": "Paint"}, "transfer")) == "department"
    assert field_of(raises(job_changes.clean_after, db, ravi, {"department": "Nowhere"}, "transfer")) == "department"
    assert field_of(raises(job_changes.clean_after, db, ravi, {"designation": "=cmd()"}, "role_change")) == "designation"
    ravi.is_active = False
    db.commit()
    assert raises(job_changes.propose, db, hr, ravi, "role_change", TODAY, {"designation": "Fitter"}).status_code == 409


# ─────────────────────────────────────────────────────────────── import

def _csv(rows):
    import csv
    import io
    keys = [c["key"] for c in bulk_import.KINDS["employees"]["columns"]]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(keys)
    for r in rows:
        w.writerow([r.get(k, "") for k in keys])
    return bulk_import.read_rows("employees", "f.csv", buf.getvalue().encode())


def _errors(plan, column):
    return [e["message"] for e in plan.errors if e["column"] == column]


def test_import_numbers_are_finite_and_capped():
    for bad in ("nan", "NaN", "inf", "-inf", "1e400"):
        with pytest.raises(ValueError):
            bulk_import._num(bad, "Total days")
    with pytest.raises(ValueError):
        bulk_import._capped(bulk_import._num("99999999", "Monthly salary"), "Monthly salary")
    assert bulk_import._num("1,500", "Amount") == 1500


def test_import_rows_follow_the_form_rules(db):  # noqa: F811
    old = make_employee(db, "Oldboss")
    old.employee_code, old.is_active = "M1", False
    ravi = make_employee(db, "Ravi")
    ravi.employee_code, ravi.email = "E1", "ravi@factory.com"
    db.add(Department(name="Paint", is_active=False))
    db.commit()
    plan = bulk_import.check(db, "employees", _csv([
        {"employee_code": "E9", "name": "Asha", "manager_code": "M1", "monthly_salary": "50000000", "department": "Paint"},
        {"employee_code": "E1", "email": "new@factory.com"}]))
    assert _errors(plan, "manager_code") and _errors(plan, "monthly_salary") and _errors(plan, "department")
    assert any("Change Email" in m for m in _errors(plan, "email"))


def test_imported_new_hires_start_probation(db):  # noqa: F811
    plan = bulk_import.check(db, "employees", _csv([{"employee_code": "E5", "name": "Asha",
                                                     "join_date": TODAY.isoformat()}]))
    bulk_import.apply(db, plan, None)
    db.commit()
    asha = db.query(Employee).filter_by(employee_code="E5").one()
    assert asha.employment_status == "probation" and asha.probation_end is not None


def test_import_errors_do_not_name_people_outside_the_scope(db):  # noqa: F811
    india, uae, office, dubai, group, layla, priya = companies(db)
    omar = make_employee(db, "Omar")
    omar.location_id, omar.email = office.id, "omar@factory.com"
    db.commit()
    org_scope.apply(db, layla)
    plan = bulk_import.check(db, "employees", _csv([{"employee_code": "E7", "name": "Zaid", "email": "omar@factory.com",
                                                     "site": "Jebel Ali"}]))
    msgs = _errors(plan, "email")
    assert msgs and all("Omar" not in m for m in msgs)


# ─────────────────────────────────────────────────────────────── dates

def test_rehire_joining_day_is_after_the_last_day(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.join_date, ravi.employment_status = datetime(2023, 4, 1), "confirmed"
    db.commit()
    c = exits.start_by_hr(db, hr, ravi, "retirement", None, TODAY - timedelta(days=1))
    exits.end_access(db, c, hr)
    assert field_of(raises(exits.rehire, db, ravi, hr, join_date=date(2019, 1, 1))) == "join_date"
    assert field_of(raises(exits.rehire, db, ravi, hr, join_date=TODAY + timedelta(days=400))) == "join_date"
    assert field_of(raises(exits.rehire, db, ravi, hr, monthly_salary=99_999_999_999)) == "monthly_salary"


def test_resign_last_day_and_notice_settings(db):  # noqa: F811
    ravi = make_employee(db, "Ravi")
    assert field_of(raises(exits.resign, db, ravi, None, None, date(2099, 12, 31))) == "requested_last_day"
    e = raises(exits.save_settings, db, {"notice_days": {"IN": 400, "XX": 30}})
    assert {tuple(x["loc"]) for x in e.detail} == {("body", "notice_days", "IN"), ("body", "notice_days", "XX")}
    assert exits.save_settings(db, {"notice_days": {"IN": 45}})["notice_days"]["IN"] == 45


def test_internship_and_probation_dates(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    asha = make_employee(db, "Asha")
    asha.employment_type = "intern"
    ravi = make_employee(db, "Ravi")
    ravi.join_date = datetime.combine(TODAY, time.min)
    db.commit()
    e = raises(internship.create, db, asha, start_date=date(1990, 1, 1), end_date=date(1991, 1, 1), by=hr)
    assert field_of(e) == "start_date"
    assert field_of(raises(probation.start, db, ravi, TODAY - timedelta(days=10))) == "start_date"
    ravi.is_active = False
    db.commit()
    assert raises(probation.start, db, ravi).status_code == 409


def test_id_document_dates_and_one_number_per_person(db):  # noqa: F811
    with pytest.raises(ValidationError):
        org_router.DocIn(kind="passport", issue_date=date(2024, 1, 1), expiry_date=date(2020, 1, 1))
    with pytest.raises(ValidationError):
        org_router.DocIn(kind="passport", expiry_date=date(2199, 1, 1))
    ravi, asha = make_employee(db, "Ravi"), make_employee(db, "Asha")
    db.add(EmployeeIdDocument(employee_id=ravi.id, kind="passport", number="Z1234567"))
    db.commit()
    e = raises(org_router._same_number, db, org_router.DocIn(kind="passport", number="z1234567"), asha.id)
    assert e.status_code == 409 and field_of(e) == "number" and "Ravi" not in str(e.detail)


def test_journey_buddy_and_anchor(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    with pytest.raises(ValidationError):
        journeys_router.JourneyIn(employee_id=ravi.id, anchor_date=date(1990, 1, 1))
    body = journeys_router.JourneyIn(employee_id=ravi.id, anchor_date=TODAY, buddy_id=ravi.id)
    assert field_of(raises(journeys_router.add_journey, body, None, db, hr)) == "buddy_id"


# ─────────────────────────────────────────────────────────────── masters and records

def test_department_switch_off_clear_and_code(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    paint = Department(name="Paint", code="PNT", is_active=True)
    weld = Department(name="Weld", is_active=True)
    db.add_all([paint, weld])
    db.commit()
    ravi = make_employee(db, "Ravi")
    department_service.assign_by_name(db, ravi, "Weld")
    upd = dept_router.DepartmentUpdate
    assert raises(dept_router.update_department, weld.id, upd(is_active=False), None, db, hr).status_code == 400
    weld.parent_id = paint.id
    db.commit()
    dept_router.update_department(weld.id, upd(parent_id=None), None, db, hr)
    assert db.get(Department, weld.id).parent_id is None                   # "None (top level)" is saved
    e = raises(dept_router.update_department, weld.id, upd(code="pnt"), None, db, hr)
    assert e.status_code == 409 and field_of(e) == "code"
    paint.is_active = False
    db.commit()
    e = raises(dept_router.update_department, weld.id, upd(parent_id=paint.id), None, db, hr)
    assert field_of(e) == "parent_id"
    with pytest.raises(department_service.UnknownDepartment):
        department_service.assign_by_name(db, ravi, "Paint", create=False)
    assert db.get(Department, paint.id).is_active is False                  # never switched back on


def test_team_rules(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    d = Department(name="Paint", is_active=True)
    db.add(d)
    db.commit()
    with pytest.raises(ValidationError):
        dept_router.TeamIn(name="   ", department_id=d.id)
    dept_router.create_team(dept_router.TeamIn(name="Night", department_id=d.id), None, db, hr)
    e = raises(dept_router.create_team, dept_router.TeamIn(name=" night ", department_id=d.id), None, db, hr)
    assert e.status_code == 409 and field_of(e) == "name"
    d.is_active = False
    db.commit()
    assert field_of(raises(dept_router.create_team, dept_router.TeamIn(name="Day", department_id=d.id), None, db, hr)) \
        == "department_id"
    assert db.query(Team).count() == 1


def test_entity_division_and_site_names(db):  # noqa: F811
    india, uae, office, dubai, group, layla, priya = companies(db)
    omar = make_employee(db, "Omar")
    omar.location_id = dubai.id
    pack = Division(entity_id=uae.id, name="Packaging")
    db.add(pack)
    db.flush()
    omar.division_id = pack.id
    db.commit()
    assert raises(org_router.change_entity, db, uae, org_router.EntityUpdate(is_active=False)).status_code == 409
    e = raises(org_router.change_entity, db, uae, org_router.EntityUpdate(name="abc india"))
    assert e.status_code == 409 and field_of(e) == "name"
    assert raises(org_router.update_division, pack.id, org_router.DivisionUpdate(is_active=False), None, db, group) \
        .status_code == 409
    for bad in ("   ", "=SUM(1)"):
        with pytest.raises(ValidationError):
            org_router.DivisionIn(name=bad)
        with pytest.raises(ValidationError):
            loc_router.LocationIn(name=bad, timezone="Asia/Kolkata")


def test_deactivating_a_manager_with_reports_is_refused(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    make_employee(db, "Ravi", manager=boss)
    e = raises(emp_router.update_employee, boss.id, EmployeeUpdate(is_active=False), db=db, current_user=hr)
    assert e.status_code == 409 and "1 report" in e.detail


def test_uploads_are_sniffed_and_never_overwrite(tmp_path):
    assert emp_router._looks_like(".pdf", b"%PDF-1.4 x") and emp_router._looks_like(".png", b"\x89PNG\r\n\x1a\nxx")
    assert not emp_router._looks_like(".pdf", b"MZ\x90\x00 an exe") and not emp_router._looks_like(".jpg", b"%PDF")
    a = emp_router._free_name(str(tmp_path), "id_proof", ".pdf")
    (tmp_path / a).write_bytes(b"x")
    b = emp_router._free_name(str(tmp_path), "id_proof", ".pdf")
    assert a != b and a.rsplit("_", 2)[0] == "id_proof" == b.rsplit("_", 2)[0]


def _doc(db, emp, status="draft", **kw):  # noqa: F811
    d = Document(employee_id=emp.id, document_type="experience_letter", filename=f"x_{emp.id}_{status}_{len(kw)}.pdf",
                 file_path="/tmp/x.pdf", status=status, **kw)
    db.add(d)
    db.commit()
    return d


def test_documents_publish_drafts_only_and_revoke_needs_a_reason(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    old = _doc(db, ravi, "archived")
    assert raises(docs_router.publish_document, old.id, None, db, hr).status_code == 409
    with pytest.raises(ValidationError):
        docs_router.RevokeRequest(reason="")
    page = docs_router.list_all_documents(None, None, None, 1, 0, db, hr)
    assert page["total"] == 1 and len(page["documents"]) == 1 and page["counts"]["archived"] == 1


def test_my_documents_letters_link_to_the_download_route(db):  # noqa: F811
    ravi = make_employee(db, "Ravi")
    d = _doc(db, ravi, "published", published_at=datetime.utcnow())
    url = vault.mine(db, ravi)["letters"][0]["url"]
    assert url == f"/api/documents/download/{d.filename}"
    assert any(getattr(r, "path", "") == "/documents/download/{filename}" for r in docs_router.router.routes)


def test_vault_check_refuses_a_repeat_or_a_replaced_document(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    d = EmployeeIdDocument(employee_id=ravi.id, kind="passport", number="Z1", status="pending")
    db.add(d)
    db.commit()
    vault.verify(db, hr, d)
    assert raises(vault.verify, db, hr, d).status_code == 409
    d.superseded = True
    db.commit()
    assert raises(vault.reject, db, hr, d, "Blurred photo").status_code == 409


def test_profile_change_name_and_text_are_plain(db):  # noqa: F811
    ravi = make_employee(db, "Ravi")
    bad = raises(profile_changes.request, db, ravi, "address", {"line": "=HYPERLINK(\"x\")", "city": "Pune"}, None, None)
    assert field_of(bad) == "line"
    with pytest.raises(HTTPException) as e:
        profile_changes._plain({"name": "<b>Ravi</b>"}, None)
    assert field_of(e.value) == "name"


# ─────────────────────────────────────────────────────────────── fuzz: huge paging and day numbers

def test_huge_page_offset_and_days_are_422_not_500(db):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import probation as prob_router
    from app.routers import profile as profile_router
    hr = make_employee(db, "Hira", role="admin")
    api = FastAPI()
    for r in (emp_router, intern_router, profile_router, docs_router, prob_router):
        api.include_router(r.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    cl = TestClient(api)
    huge = "9223372036854775808"
    for url in (f"/api/internships?ending_days={huge}", "/api/internships?ending_days=3651", "/api/internships?ending_days=-1",
                f"/api/employees?page={huge}", "/api/employees?page=100001", f"/api/directory?page={huge}",
                f"/api/documents?offset={huge}", "/api/probation?days=366", f"/api/probation?days={huge}"):
        r = cl.get(url)
        assert r.status_code == 422, (url, r.status_code, r.text)
    assert cl.get("/api/internships?ending_days=3650").status_code == 200
    assert cl.get("/api/employees?page=100000").json()["items"] == []
    assert cl.get("/api/directory?page=2").status_code == 200
    assert profile_changes.directory_page(db, hr, page=10 ** 20)["page"] == profile_changes.DIRECTORY_PAGE_LAST


# ─────────────────────────────────────────────────────────────── owner decisions (2026-12-09)

def test_a_second_change_to_a_scheduled_field_is_refused(db):  # noqa: F811
    from app.models.job import JobChange
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss")
    ravi = make_employee(db, "Ravi")
    ravi.designation = "Fitter"
    db.add(JobChange(employee_id=ravi.id, kind="role_change", effective_date=TODAY + timedelta(days=20),
                     before={"designation": "Fitter"}, after={"designation": "Lead"}, status="approved",
                     proposed_by=hr.id, source="manual"))
    db.commit()
    e = raises(job_changes.propose, db, hr, ravi, "promotion", TODAY + timedelta(days=30), {"designation": "Head"})
    assert e.status_code == 409 and "approved from" in e.detail
    jc = job_changes.propose(db, hr, ravi, "manager_change", TODAY + timedelta(days=5), {"reporting_manager_id": boss.id})
    assert jc.status == "pending"


def test_internship_starts_on_or_after_joining(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    asha = make_employee(db, "Asha")
    asha.employment_type = "intern"
    asha.join_date = datetime.combine(TODAY, time.min)
    db.commit()
    e = raises(internship.create, db, asha, start_date=TODAY - timedelta(days=5), end_date=TODAY + timedelta(days=90), by=hr)
    assert field_of(e) == "start_date" and "joining" in e.detail[0]["msg"]
    assert internship.create(db, asha, start_date=TODAY, end_date=TODAY + timedelta(days=90), by=hr).start_date == TODAY


def test_import_updates_write_audit_and_job_history(db):  # noqa: F811
    from app.models.job import JobChange
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.employee_code, ravi.designation, ravi.phone = "E1", "Fitter", "9800000001"
    db.commit()
    plan = bulk_import.check(db, "employees", _csv([{"employee_code": "E1", "designation": "Welder"}]))
    assert not plan.errors
    res = bulk_import.apply(db, plan, hr.id)
    db.commit()
    [c] = res["changes"]
    assert c["id"] == ravi.id and c["changes"]["designation"] == {"from": "Fitter", "to": "Welder"}
    assert "phone" not in c["changes"]
    jc = db.query(JobChange).filter_by(employee_id=ravi.id, kind="edit").one()
    assert jc.reason == "Bulk import" and jc.after == {"designation": "Welder"} and jc.proposed_by == hr.id


def test_one_privacy_draft_at_a_time(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    first = privacy.save_notice(db, hr, {})
    e = raises(privacy.save_notice, db, hr, {})
    assert e.status_code == 409 and f"Version {first.version}" in e.detail
    privacy.publish(db, hr, first)
    assert privacy.save_notice(db, hr, {}).version == first.version + 1
