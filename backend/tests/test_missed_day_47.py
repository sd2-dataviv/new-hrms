"""Roadmap 47 A: a working day with no punch is not always absent (office network sign-in, camera down)."""
from datetime import date, datetime

import pytest

from app.models.device import Camera, DeviceOutage
from app.models.location import Location
from app.models.notification import Notification
from app.models.security import LoginEvent
from app.routers import attendance as attendance_router
from app.routers import org as org_router
from app.services import attendance_status, attendance_summary, missed_day, payroll_service
from test_office_mode_45 import SALARY, WORKDAYS, company, emp, november, pay, work  # noqa: F401  (fixtures)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
DAY = date(2026, 10, 14)            # a Wednesday; the default shift is 10:00-19:00 IST (04:30-13:30 UTC)


def all_but(db, emp, missed=DAY):
    for d in WORKDAYS:
        if d != missed:
            work(db, emp, d)


def site(db, ips=None) -> Location:
    loc = db.query(Location).first()
    loc.office_ips = ips
    db.commit()
    return loc


def login(db, emp, at, ip="49.207.1.10", ok=True):
    db.add(LoginEvent(employee_id=emp.id, ok=ok, ip_address=ip, at=at))
    db.commit()


def outage(db, start, end, direction="entry"):
    loc = site(db)
    cam = Camera(name="Front Door", location_id=loc.id, direction=direction, is_active=True)
    db.add(cam)
    db.flush()
    db.add(DeviceOutage(camera_id=cam.id, location_id=loc.id, started_at=start, ended_at=end, reason="test"))
    db.commit()


def status(db, emp, day=DAY):
    return attendance_status.statuses_for_range(db, emp, day, day)[day][0]


def test_office_network_sign_in_makes_the_day_present_and_paid(db, emp):
    company(db)
    site(db, ["49.207.1.0/24"])
    all_but(db, emp)
    login(db, emp, datetime(2026, 10, 14, 5, 0))              # 10:30 IST
    st = status(db, emp)
    assert (st.status, st.via) == ("present", missed_day.OFFICE_NETWORK) and "10:30" in st.note
    r = pay(db, emp)
    assert r.lop_days == 0
    m = attendance_summary.month(db, emp, 2026, 10)
    assert m["office_network_days"] == 1 and m["absent_days"] == 0


def test_sign_in_from_elsewhere_or_failed_or_off_shift_stays_absent(db, emp):
    company(db)
    site(db, ["49.207.1.0/24"])
    login(db, emp, datetime(2026, 10, 14, 5, 0), ip="8.8.8.8")
    login(db, emp, datetime(2026, 10, 14, 6, 0), ok=False)
    login(db, emp, datetime(2026, 10, 14, 18, 0))             # 23:30 IST, after the shift
    assert status(db, emp).status == "absent"


def test_no_office_ips_means_no_network_signal(db, emp):
    company(db)
    site(db, None)
    login(db, emp, datetime(2026, 10, 14, 5, 0))
    assert status(db, emp).status == "absent"


def test_entry_camera_down_in_the_shift_needs_check_and_is_paid_by_default(db, emp):
    company(db)
    all_but(db, emp)
    outage(db, datetime(2026, 10, 14, 3, 40), datetime(2026, 10, 14, 6, 10))   # 09:10-11:40 IST
    st = status(db, emp)
    assert st.status == attendance_status.NEEDS_CHECK and st.paid
    assert st.note == "Front Door was offline 10:00–11:40"
    assert pay(db, emp).lop_days == 0
    assert attendance_summary.month(db, emp, 2026, 10)["needs_check_days"] == 1


def test_unpaid_until_checked_cuts_the_day(db, emp):
    e = company(db)
    org_router.change_entity(db, e, org_router.EntityUpdate(needs_check_pay="unpaid"))
    db.commit()
    from app.services import office_mode
    office_mode.forget(db)
    assert org_router._entity_view(e)["needs_check_pay"] == "unpaid"
    all_but(db, emp)
    outage(db, datetime(2026, 10, 14, 3, 40), datetime(2026, 10, 14, 6, 10))
    assert not status(db, emp).paid
    assert pay(db, emp).lop_days == 1


def test_outage_outside_the_shift_or_on_a_watch_camera_stays_absent(db, emp):
    company(db)
    outage(db, datetime(2026, 10, 14, 15, 0), datetime(2026, 10, 14, 17, 0))   # 20:30-22:30 IST
    assert status(db, emp).status == "absent"


def test_watch_only_camera_down_stays_absent(db, emp):
    company(db)
    outage(db, datetime(2026, 10, 14, 3, 40), datetime(2026, 10, 14, 6, 10), direction="watch")
    assert status(db, emp).status == "absent"


def test_fixed_salary_and_punched_days_are_unchanged(db, emp):
    company(db, pay_mode="fixed")
    outage(db, datetime(2026, 10, 14, 3, 40), datetime(2026, 10, 14, 6, 10))
    assert status(db, emp).status == attendance_status.NO_PUNCH
    work(db, emp, date(2026, 10, 15))
    assert status(db, emp, date(2026, 10, 15)).status == "present"


def test_payroll_list_and_morning_notice(db, emp):
    company(db)
    hr = make_employee(db, "Hema", role="admin")
    outage(db, datetime(2026, 10, 14, 3, 40), datetime(2026, 10, 14, 6, 10))
    out = attendance_router.needs_check_days(month=10, year=2026, db=db, _=hr)
    assert out["days"] == 2 and {p["employee_id"] for p in out["people"]} == {emp.id, hr.id}   # HR too
    assert out["people"][0]["days"] == [{"date": "2026-10-14", "note": "Front Door was offline 10:00–11:40"}]
    assert missed_day.tell_needs_check(db, date(2026, 10, 15)) == {"people": 2}
    n = db.query(Notification).filter(Notification.employee_id == emp.id).one()
    assert "14 Oct" in n.title and "Front Door" in n.message
    assert missed_day.tell_needs_check(db, date(2026, 10, 16)) == {"people": 0}


def test_codes_and_counts_know_needs_check(db, emp):
    from app.services import perf_measures, statutory_files
    assert statutory_files.CODES["needs_check"] == "NC"
    company(db)
    all_but(db, emp)
    outage(db, datetime(2026, 10, 14, 3, 40), datetime(2026, 10, 14, 6, 10))
    a = perf_measures.attendance(db, [emp], date(2026, 10, 1), date(2026, 10, 31), date(2026, 11, 10))[emp.id]
    assert a["absent"] == 0 and a["working"] == len(WORKDAYS)
    assert payroll_service.day_value(status(db, emp), attendance_status.DEFAULT_POLICY, DAY) == (1.0, 0.0)
