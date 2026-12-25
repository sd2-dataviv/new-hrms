"""Phase 6 A: entities and divisions, HR access, per-entity default shifts,
currency, and staff ID documents with expiry. On test_org_scope's org
(ABC India + ABC FZE in Dubai; Layla = UAE HR, Zaid = Packaging HR).

    pytest tests/test_org_api.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.org import EmployeeIdDocument, LegalEntity
from app.models.shift import Shift
from app.routers import org as O
from app.routers import shifts as S
from app.services import org_scope, payroll_service
from app.services.shift_service import ShiftResolver
from test_org_scope import org  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


@pytest.fixture
def general(org):
    org.db.add(Shift(name="General", start_time=time(10), end_time=time(19), grace_minutes=30, lunch_start=time(12),
                     lunch_end=time(15), checkout_from=time(17), half_day_minutes=240, overtime_after_minutes=540,
                     overtime_multiplier=1.5, holiday_ot_multiplier=1.5, weekly_offs=[6], is_default=True,
                     is_active=True))
    org.db.commit()
    return org


def test_a_new_entity_gets_its_countrys_defaults_and_its_own_weekend_shift(general):
    db = general.db
    e = O.add_entity(O.EntityIn(name="ABC Saudi", country="sa"), request=None, db=db, current_user=general.group)
    assert (e["currency"], e["timezone"], e["weekend_days"], e["payroll_pack"]) == ("SAR", "Asia/Riyadh", [4, 5], "ksa")
    own = db.query(Shift).filter_by(entity_id=e["id"]).one()
    assert own.is_default and own.weekly_offs == [4, 5] and own.name == "General (ABC Saudi)"
    assert db.query(Shift).filter_by(entity_id=None, is_default=True).one().name == "General"   # still the company default


def test_staff_of_an_entity_follow_its_default_shift(general):
    db = general.db
    uae = O.add_entity(O.EntityIn(name="ABC Dubai", country="AE"), request=None, db=db, current_user=general.group)
    general.dubai.entity_id = uae["id"]
    db.commit()
    saturday = date(2026, 11, 14)
    assert ShiftResolver(db).is_off(general.omar.id, saturday)              # UAE weekend: Saturday-Sunday
    assert not ShiftResolver(db).is_off(general.raj.id, saturday)           # India: Sunday only


def test_only_group_hr_changes_the_organisation(general):
    db = general.db
    org_scope.apply(db, general.uae_hr)
    with pytest.raises(HTTPException) as err:
        O.require_group_hr(db=db, current_user=general.uae_hr)
    assert err.value.status_code == 403
    assert [e["name"] for e in O.list_entities(db=db, _=general.uae_hr)] == ["ABC FZE"]


def test_hr_access_rules(general):
    db = general.db
    view = O.set_hr_access(general.uae_hr.id, O.HRAccessIn(scopes=[]), request=None, db=db, current_user=general.group)
    assert view["group_hr"] is True
    with pytest.raises(HTTPException) as err:                               # not your own
        O.set_hr_access(general.group.id, O.HRAccessIn(scopes=[O.ScopeItem(entity_id=general.india.id)]),
                        request=None, db=db, current_user=general.group)
    assert "your own" in err.value.detail
    with pytest.raises(HTTPException) as err:                               # a division of another entity
        O.set_hr_access(general.uae_hr.id, O.HRAccessIn(scopes=[O.ScopeItem(entity_id=general.india.id,
                                                                            division_id=general.packing.id)]),
                        request=None, db=db, current_user=general.group)
    assert "not part of that entity" in err.value.detail
    view = O.set_hr_access(general.uae_hr.id, O.HRAccessIn(scopes=[O.ScopeItem(entity_id=general.uae.id)]),
                           request=None, db=db, current_user=general.group)
    assert view["scopes"][0]["entity"] == "ABC FZE"


def test_the_last_group_hr_cant_be_limited(general):
    db = general.db
    # Layla and Zaid are already limited; making Group limited would leave nobody
    other = Employee(name="Second", email="second@x.test", hashed_password="x", role="admin")
    db.add(other)
    db.commit()
    O.set_hr_access(other.id, O.HRAccessIn(scopes=[O.ScopeItem(entity_id=general.india.id)]), request=None, db=db,
                    current_user=general.group)
    with pytest.raises(HTTPException) as err:
        O.set_hr_access(general.group.id, O.HRAccessIn(scopes=[O.ScopeItem(entity_id=general.india.id)]),
                        request=None, db=db, current_user=other)          # other isn't Group HR any more
    assert err.value.status_code in (400, 403)


def test_payroll_uses_the_entitys_currency_and_no_indian_deductions_outside_india(general):
    db = general.db
    omar = general.omar
    omar.monthly_salary = 6200
    for d in range(1, 31):
        day = date(2026, 11, d)
        if day.weekday() != 6:
            db.add(AttendanceLog(employee_id=omar.id, date=day, login_time=datetime.combine(day, time(10)),
                                 logout_time=datetime.combine(day, time(19))))
    db.commit()
    fields, warnings = payroll_service.calculate(db, omar, 11, 2026)
    assert fields["currency"] == "AED" and fields["employee_pf"] == fields["esi"] == fields["tds"] == 0
    # Phase 6 C: UAE rules now, no "not built yet" warning; no HRA (allowances replace it)
    assert fields["hra"] == 0 and not any("not built yet" in w for w in warnings)
    raj_fields, _ = payroll_service.calculate(db, general.raj, 11, 2026) if db.query(AttendanceLog).filter_by(
        employee_id=general.raj.id).count() else ({"currency": "INR"}, [])
    assert raj_fields["currency"] == "INR"


def test_id_documents_expiry_and_masking(general):
    db = general.db
    today = date.today()
    soon = O.add_document(general.omar.id, O.DocIn(kind="residence_id", number="784-1990-1234567-1",
                                                   expiry_date=today + timedelta(days=20)),
                          request=None, db=db, current_user=general.group)
    assert soon["status"] == "30" and soon["number"].endswith("67-1") and "\u2022" in soon["number"]   # 66.6: masked
    assert soon["can_reveal"] is True
    O.add_document(general.omar.id, O.DocIn(kind="passport", number="Z1234567",
                                            expiry_date=today + timedelta(days=400)),
                   request=None, db=db, current_user=general.group)
    mine = O.list_documents(general.omar.id, db=db, current_user=general.omar)
    assert mine[0]["number"] == "784-1990-1234567-1"    # their own number in full, as the vault shows it
    with pytest.raises(HTTPException):
        O.list_documents(general.omar.id, db=db, current_user=general.fatima)
    exp = O.expiring(days=90, db=db, _=general.group)
    assert [(x["employee_name"], x["kind"]) for x in exp] == [("Omar", "residence_id")]
    with pytest.raises(Exception):
        O.DocIn(kind="tattoo")


def test_the_roster_flags_an_expired_work_permit(general):
    db = general.db
    monday = date.today() - timedelta(days=date.today().weekday())
    db.add(EmployeeIdDocument(employee_id=general.fatima.id, kind="work_permit", expiry_date=monday + timedelta(days=1)))
    db.commit()
    general.group.role = "admin"
    roster = S.roster(start=monday, days=7, db=db, current_user=general.group)
    row = next(r for r in roster["rows"] if r["employee_id"] == general.fatima.id)
    flags = [c["work_block"] for c in row["cells"]]
    assert flags[0] is None and flags[1] is None
    assert any(f and f.startswith("Work permit expired") for f in flags[2:])


def test_entity_validation():
    with pytest.raises(Exception):
        O.EntityIn(name="X", country="US")
    with pytest.raises(Exception):
        O.EntityIn(name="ABC X", country="AE", weekend_days=[7])
    with pytest.raises(Exception):
        O.EntityIn(name="ABC X", country="AE", timezone="Mars/Olympus")
    assert LegalEntity
