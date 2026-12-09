"""Roadmap 41 migration batch: two-tab versions (412), one open profile request / exit / internship,
the import batch's company, piece rates kept on production entries, hr_policies.is_active not null.

    pytest tests/test_sweep_migrations_41.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.models.agency import Agency
from app.models.benefits import BenefitPlan
from app.models.custom_field import CustomField
from app.models.department import Department
from app.models.employee import Employee
from app.models.exit import ExitCase
from app.models.hr_policy import HRPolicy
from app.models.imports import ImportBatch
from app.models.internship import Internship
from app.models.journey import JourneyTemplate
from app.models.location import Location
from app.models.org import Division, HRScope, LegalEntity
from app.models.profile_change import ProfileChangeRequest
from app.models.shift import Shift
from app.models.shopfloor import PieceRate, ProductionEntry
from app.routers import agencies as agency_router
from app.routers import benefits as benefits_router
from app.routers import custom_fields as cf_router
from app.routers import departments as dept_router
from app.routers import imports as imports_router
from app.routers import journeys as journeys_router
from app.routers import locations as loc_router
from app.routers import org as org_router
from app.routers import shifts as shifts_router
from app.services import exits, internship, org_scope, profile_changes, shopfloor
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OLD = datetime(2026, 1, 1, 9, 0, 0)


def conflict(fn, *a, **kw):
    with pytest.raises(StarletteHTTPException) as e:
        fn(*a, **kw)
    assert e.value.status_code == 412 and "changed by someone else" in e.value.detail
    assert getattr(e.value, "code", None) == "edit_conflict"


def aged(db, row):  # noqa: F811
    """Pretend the row was last saved long ago: its version is OLD."""
    row.updated_at = OLD
    db.commit()
    return OLD.isoformat()


def stale():
    return f'"{(OLD - timedelta(days=1)).isoformat()}"'


# ─────────────────────────────────────────────────────────────── versions

def test_department_save_from_an_old_copy_is_refused(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    d = Department(name="Stores", is_active=True)
    db.add(d)
    db.commit()
    v = aged(db, d)
    conflict(dept_router.update_department, d.id, dept_router.DepartmentUpdate(description="x"), None, db, hr, stale())
    out = dept_router.update_department(d.id, dept_router.DepartmentUpdate(description="Spares"), None, db, hr, f'"{v}"')
    assert out["description"] == "Spares" and out["version"] and out["version"] != v
    assert dept_router.update_department(d.id, dept_router.DepartmentUpdate(code="ST"), None, db, hr, None)["code"] == "ST"


def test_site_entity_and_division_versions(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    loc = db.query(Location).filter(Location.is_default == True).one()  # noqa: E712
    v = aged(db, loc)
    conflict(loc_router.update_location, loc.id, loc_router.LocationUpdate(state="MH"), None, db, hr, stale())
    out = loc_router.update_location(loc.id, loc_router.LocationUpdate(state="MH"), None, db, hr, v)
    assert out["state"] == "MH" and out["version"] != v

    ent = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, is_default=True)
    db.add(ent)
    db.commit()
    v = aged(db, ent)
    conflict(org_router.update_entity, ent.id, org_router.EntityUpdate(address="Pune"), None, db, hr, stale())
    out = org_router.update_entity(ent.id, org_router.EntityUpdate(address="Pune"), None, db, hr, v)
    assert out["address"] == "Pune" and out["version"] != v

    div = Division(entity_id=ent.id, name="Plastics", is_active=True)
    db.add(div)
    db.commit()
    v = aged(db, div)
    assert org_router._entity_view(ent)["divisions"][0]["version"] == v
    conflict(org_router.update_division, div.id, org_router.DivisionUpdate(code="PL"), None, db, hr, stale())
    out = org_router.update_division(div.id, org_router.DivisionUpdate(code="PL"), None, db, hr, v)
    assert out["code"] == "PL" and out["version"] != v


def test_custom_field_shift_agency_versions(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    f = CustomField(key="blood", label="Blood Group", type="text", entity="employee")
    db.add(f)
    db.commit()
    v = aged(db, f)
    conflict(cf_router.update_field, f.id, cf_router.FieldUpdate(label="Blood"), None, db, hr, stale())
    assert cf_router.update_field(f.id, cf_router.FieldUpdate(label="Blood"), None, db, hr, v)["version"] != v

    s = db.query(Shift).filter(Shift.is_default == True).one()  # noqa: E712
    v = aged(db, s)
    conflict(shifts_router.update_shift, s.id, shifts_router.ShiftUpdate(grace_minutes=10), None, db, hr, stale())
    out = shifts_router.update_shift(s.id, shifts_router.ShiftUpdate(grace_minutes=10), None, db, hr, v)
    assert out["version"] != v

    a = Agency(name="Shakti Manpower", is_active=True)
    db.add(a)
    db.commit()
    v = aged(db, a)
    conflict(agency_router.update_agency, a.id, agency_router.AgencyUpdate(notes="x"), None, db, hr, stale())
    out = agency_router.update_agency(a.id, agency_router.AgencyUpdate(notes="Night shift"), None, db, hr, v)
    assert out["notes"] == "Night shift" and out["version"] != v


def test_journey_template_steps_only_change_is_a_new_version(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    t = JourneyTemplate(kind="onboarding", name="Factory joiners", conditions={}, is_active=True)
    db.add(t)
    db.commit()
    v = aged(db, t)
    step = journeys_router.StepIn(title="Collect the ID card")
    conflict(journeys_router.update_template, t.id, journeys_router.TemplateUpdate(steps=[step]), None, db, hr, stale())
    out = journeys_router.update_template(t.id, journeys_router.TemplateUpdate(steps=[step]), None, db, hr, v)
    assert out["version"] and out["version"] != v and len(out["steps"]) == 1
    conflict(journeys_router.update_template, t.id, journeys_router.TemplateUpdate(steps=[step]), None, db, hr, f'"{v}"')


def test_benefit_plan_version(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    p = BenefitPlan(kind="health", name="GMC 2026-27", valid_from=date(2026, 4, 1), valid_to=date(2027, 3, 31))
    db.add(p)
    db.commit()
    aged(db, p)
    conflict(benefits_router.update_plan, p.id, benefits_router.PlanIn(insurer="Star"), None, db, hr, stale())


def test_versions_in_lists(db):  # noqa: F811
    d = Department(name="Paint", is_active=True)
    db.add(d)
    db.commit()
    assert dept_router._serialise(db, d)["version"] == d.updated_at.isoformat()
    s = db.query(Shift).first()
    assert shifts_router._serialise(s)["version"] == s.updated_at.isoformat()


# ─────────────────────────────────────────────────────────────── one open row

def test_one_open_exit_per_person(db, monkeypatch):  # noqa: F811
    ravi = make_employee(db, "Ravi")
    db.add(ExitCase(employee_id=ravi.id, kind="resignation", started_by="employee", status="requested"))
    db.commit()
    db.add(ExitCase(employee_id=ravi.id, kind="resignation", started_by="employee", status="approved"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(ExitCase(employee_id=ravi.id, kind="resignation", started_by="employee", status="withdrawn"))
    db.commit()                                              # closed ones never clash
    # two tabs at once: the service's check passes for both, the index stops the second
    monkeypatch.setattr(exits, "open_case", lambda db, emp_id: None)
    with pytest.raises(HTTPException) as e:
        exits.resign(db, ravi, None, "Moving", None)
    assert e.value.status_code == 409 and "already have a resignation" in e.value.detail


def test_one_current_internship_per_person(db, monkeypatch):  # noqa: F811
    asha = make_employee(db, "Asha")
    asha.employment_type, asha.join_date = "intern", datetime(2026, 6, 1)
    db.add(Internship(employee_id=asha.id, status="active", start_date=date(2026, 6, 1), end_date=date(2026, 12, 31)))
    db.commit()
    monkeypatch.setattr(internship, "current", lambda db, emp_id, statuses=None: None)
    with pytest.raises(HTTPException) as e:
        internship.create(db, asha, start_date=date.today(), end_date=date.today() + timedelta(days=60))
    assert e.value.status_code == 409 and "not finished" in e.value.detail
    db.add(Internship(employee_id=asha.id, status="completed", start_date=date(2025, 1, 1), end_date=date(2025, 3, 1)))
    db.commit()


def test_one_waiting_profile_request_per_group(db):  # noqa: F811
    meena = make_employee(db, "Meena")
    db.add(ProfileChangeRequest(employee_id=meena.id, group="contact", new_values={}, status="pending"))
    db.commit()
    db.add(ProfileChangeRequest(employee_id=meena.id, group="address", new_values={}, status="pending"))
    db.commit()                                              # another group: fine
    db.add(ProfileChangeRequest(employee_id=meena.id, group="contact", new_values={}, status="pending"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(ProfileChangeRequest(employee_id=meena.id, group="contact", new_values={}, status="rejected"))
    db.commit()


def test_profile_request_race_is_a_friendly_409(db, monkeypatch):  # noqa: F811
    meena = make_employee(db, "Meena")
    group = next(iter(profile_changes.GROUPS))
    db.add(ProfileChangeRequest(employee_id=meena.id, group=group, new_values={}, status="pending"))
    db.commit()
    from sqlalchemy.orm import Query
    real_first = Query.first

    def first(self):                                         # the up-front check misses the other tab's row
        if self.column_descriptions and self.column_descriptions[0].get("entity") is ProfileChangeRequest:
            return None
        return real_first(self)
    monkeypatch.setattr(Query, "first", first)
    monkeypatch.setattr(profile_changes, "_clean", lambda db, emp, g, v: {})
    monkeypatch.setattr(profile_changes, "_plain", lambda new, note: None)
    monkeypatch.setattr(profile_changes, "PROOF_NEEDED", set())
    monkeypatch.setattr(profile_changes, "current", lambda db, emp, g: {})
    with pytest.raises(HTTPException) as e:
        profile_changes.request(db, meena, group, {}, None, None)
    assert e.value.status_code == 409 and "already waiting for HR" in e.value.detail


# ─────────────────────────────────────────────────────────────── import batches by company

def test_import_batches_belong_to_the_hrs_company(db):  # noqa: F811
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    db.query(Location).filter(Location.is_default == True).one().entity_id = india.id  # noqa: E712
    db.add(Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True))
    db.commit()
    group = make_employee(db, "Group", role="admin")
    layla = make_employee(db, "Layla", role="admin")
    omar = make_employee(db, "Omar", role="admin")
    priya = make_employee(db, "Priya", role="admin")
    db.add_all([HRScope(employee_id=layla.id, entity_id=uae.id), HRScope(employee_id=omar.id, entity_id=uae.id),
                HRScope(employee_id=priya.id, entity_id=india.id)])
    db.commit()

    org_scope.apply(db, layla)
    assert imports_router._batch_entity(db) == uae.id
    org_scope.apply(db, group)
    assert imports_router._batch_entity(db) is None
    db.add_all([ImportBatch(kind="employees", file_name="uae.xlsx", created_by=layla.id, entity_id=uae.id),
                ImportBatch(kind="employees", file_name="india.xlsx", created_by=priya.id, entity_id=india.id),
                ImportBatch(kind="employees", file_name="group.xlsx", created_by=group.id, entity_id=None)])
    db.commit()

    def seen(user):
        org_scope.apply(db, user)
        return sorted(b["file_name"] for b in imports_router.batches(db, user))
    assert seen(group) == ["group.xlsx", "india.xlsx", "uae.xlsx"]
    assert seen(omar) == ["uae.xlsx"]                          # another HR of the same company
    assert seen(priya) == ["india.xlsx"]
    uae_batch = db.query(ImportBatch).filter(ImportBatch.file_name == "uae.xlsx").one()
    org_scope.apply(db, priya)
    assert imports_router._mine(db, priya, uae_batch) is False
    org_scope.apply(db, omar)
    assert imports_router._mine(db, omar, uae_batch) is True
    org_scope.apply(db, group)


# ─────────────────────────────────────────────────────────────── piece rates and policies

def test_a_later_rate_change_does_not_rewrite_past_pay(db):  # noqa: F811
    ravi = make_employee(db, "Ravi")
    ravi.pay_basis = "piece"
    r = PieceRate(code="STITCH", name="Stitching", unit="piece", rate=2.0, target_per_day=100, incentive_rate=1.0)
    db.add(r)
    db.commit()
    e = ProductionEntry(employee_id=ravi.id, date=date(2026, 10, 5), piece_rate_id=r.id, quantity=150)
    shopfloor.snapshot_rates(e, r)
    db.add(e)
    db.commit()
    r.rate, r.target_per_day, r.incentive_rate = 5.0, 50, 3.0
    db.commit()
    assert shopfloor.production_pay(db, ravi, 2026, 10)[0] == 300.0          # 150 x the 2.00 it was entered at
    ravi.pay_basis = "monthly"
    assert shopfloor.production_pay(db, ravi, 2026, 10)[0] == 50.0           # (150 - 100) x 1.00
    old = ProductionEntry(employee_id=ravi.id, date=date(2026, 9, 5), piece_rate_id=r.id, quantity=10)
    db.add(old)                                                              # an entry from before the snapshot
    db.commit()
    ravi.pay_basis = "piece"
    assert shopfloor.production_pay(db, ravi, 2026, 9)[0] == 50.0            # the live rate, as before


def test_hr_policy_is_active_is_never_null(db):  # noqa: F811
    assert HRPolicy.__table__.c.is_active.nullable is False
    p = HRPolicy(policy_name="Leave policy", category="leave", description="x")
    db.add(p)
    db.commit()
    assert p.is_active is True
