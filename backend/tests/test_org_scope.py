"""Phase 6 A: entity-scoped HR access, enforced on every query and write.

Two entities (India, UAE), a site each, staff in each; an HR Head limited to
the UAE sees only UAE people and their records, can't change or add records
for India staff; Group HR sees everyone; a division scope is narrower still.

    pytest tests/test_org_scope.py -v
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

from datetime import date, datetime, time

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.database import Base
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import Division, HRScope, LegalEntity
from app.models.payroll import PayrollRecord
from app.services import org_scope

pytestmark = pytest.mark.unit


@pytest.fixture
def org():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    pune = Location(name="Pune plant", timezone="Asia/Kolkata", is_default=True, entity_id=india.id)
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id)
    db.add_all([pune, dubai])
    db.flush()
    packing = Division(entity_id=uae.id, name="Packaging")
    db.add(packing)
    db.flush()
    mk = lambda name, role="employee", **kw: Employee(name=name, email=f"{name.lower()}@x.test",  # noqa: E731
                                                      hashed_password="x", role=role, **kw)
    group = mk("Group", "admin")
    raj = mk("Raj", location_id=pune.id)
    nolocation = mk("Nosite")                                  # no site: the default site (India)
    omar = mk("Omar", location_id=dubai.id, division_id=packing.id)
    fatima = mk("Fatima", location_id=dubai.id)
    uae_hr = mk("Layla", "admin", location_id=dubai.id)
    pack_hr = mk("Zaid", "admin", location_id=dubai.id)
    db.add_all([group, raj, nolocation, omar, fatima, uae_hr, pack_hr])
    db.flush()
    db.add_all([HRScope(employee_id=uae_hr.id, entity_id=uae.id),
                HRScope(employee_id=pack_hr.id, entity_id=uae.id, division_id=packing.id)])
    for e in (raj, omar, fatima):
        db.add(AttendanceLog(employee_id=e.id, date=date(2026, 11, 10), login_time=datetime(2026, 11, 10, 9)))
        db.add(PayrollRecord(employee_id=e.id, month=10, year=2026, basic_salary=1000, gross_salary=1000,
                             net_salary=1000, bonus=0, employee_pf=0, employer_pf=0, esi=0, tds=0, deductions=0))
    db.commit()
    ns = dict(db=db, india=india, uae=uae, pune=pune, dubai=dubai, packing=packing, group=group, raj=raj,
              nosite=nolocation, omar=omar, fatima=fatima, uae_hr=uae_hr, pack_hr=pack_hr)
    yield type("Org", (), ns)
    db.close()
    engine.dispose()


def names(db):
    return sorted(e.name for e in db.query(Employee).all())


def test_group_hr_and_staff_are_not_limited(org):
    db = org.db
    assert org_scope.apply(db, org.group) is None and org_scope.is_group_hr(db, org.group)
    assert org_scope.apply(db, org.raj) is None
    assert len(names(db)) == 7


def test_an_hr_head_of_one_entity_sees_only_its_people_and_records(org):
    db = org.db
    scope = org_scope.apply(db, org.uae_hr)
    assert scope.label == "ABC FZE" and not org_scope.is_group_hr(db, org.uae_hr)
    assert names(db) == ["Fatima", "Layla", "Omar", "Zaid"]
    assert db.get(Employee, org.raj.id) is None or org.raj.id not in scope.employee_ids
    assert {l.employee_id for l in db.query(AttendanceLog).all()} == {org.omar.id, org.fatima.id}
    assert db.query(func.count(PayrollRecord.id)).scalar() == 2
    assert [l.name for l in db.query(Location).all()] == ["Jebel Ali"]
    assert [e.name for e in db.query(LegalEntity).all()] == ["ABC FZE"]


def test_a_division_hr_sees_only_that_division(org):
    db = org.db
    org_scope.apply(db, org.pack_hr)
    assert names(db) == ["Omar", "Zaid"]


def test_staff_without_a_site_belong_to_the_default_entity(org):
    db = org.db
    db.add(HRScope(employee_id=org.group.id, entity_id=org.india.id))      # make "Group" an India HR
    db.commit()
    org_scope.apply(db, org.group)
    assert names(db) == ["Group", "Nosite", "Raj"]


def test_writes_outside_the_scope_are_refused(org):
    db = org.db
    raj_id = org.raj.id
    org_scope.apply(db, org.uae_hr)
    db.add(AttendanceLog(employee_id=raj_id, date=date(2026, 11, 11), login_time=datetime(2026, 11, 11, 9)))
    with pytest.raises(HTTPException) as err:
        db.commit()
    assert err.value.status_code == 403 and "outside the entities" in err.value.detail
    db.rollback()
    with pytest.raises(HTTPException):                                     # a new hire at an India site
        db.add(Employee(name="Sneaky", email="s@x.test", hashed_password="x", role="employee",
                        location_id=org.pune.id))
        db.commit()
    db.rollback()


def test_an_hr_head_can_add_people_and_records_in_their_entity(org):
    db = org.db
    org_scope.apply(db, org.uae_hr)
    new = Employee(name="Ali", email="ali@x.test", hashed_password="x", role="employee", location_id=org.dubai.id)
    db.add(new)
    db.flush()
    db.add(AttendanceLog(employee_id=new.id, date=date(2026, 11, 11), login_time=datetime(2026, 11, 11, 9)))
    db.commit()                                                            # allowed: grows the scope
    assert "Ali" in names(db)


def test_a_query_can_opt_out_for_checks_like_duplicate_emails(org):
    db = org.db
    org_scope.apply(db, org.uae_hr)
    assert db.query(Employee).execution_options(skip_scope=True).filter_by(email="raj@x.test").first() is not None


def test_entity_of_follows_the_site(org):
    db = org.db
    assert org_scope.entity_of(db, org.omar).name == "ABC FZE"
    assert org_scope.entity_of(db, org.nosite).name == "ABC India"
    _ = time


def test_joiners_before_day_one_by_site(org):
    """Sweep: a joiner has no employee record until Day 1; the HR of their site still sees them."""
    from app.models.candidate import Candidate
    db = org.db
    db.add_all([Candidate(name="New Dubai", phone="+971500000001", location_id=org.dubai.id, designation="Packer",
                          joining_date=date(2026, 12, 20)),
                Candidate(name="New Pune", phone="+919800000001", location_id=org.pune.id, designation="Welder",
                          joining_date=date(2026, 12, 20))])
    db.commit()
    org_scope.apply(db, org.uae_hr)
    try:
        assert [c.name for c in db.query(Candidate).all()] == ["New Dubai"]
    finally:
        db.info.pop(org_scope.SCOPE_KEY, None)
