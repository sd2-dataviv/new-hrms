"""§74 (§66 phase 8): the employment history (every writer leaves a dated event, the fold, corrections, the daily
check), the application stage history and days per stage, and the migration's rebuild helpers.

    pytest tests/test_workforce_history.py -v
"""
import importlib.util
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.employee import Employee
from app.models.job import JobChange
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.workforce import ApplicationStageEvent, EmploymentEvent
from app.routers import employees as employees_router
from app.schemas.employee import EmployeeUpdate
from app.services import employment_history as eh
from app.services import job_changes, location_service, recruit_stage_history
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 10)


@pytest.fixture(autouse=True)
def installed(monkeypatch, tmp_path):
    eh.install()
    recruit_stage_history.install()
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(timezone.utc))
    monkeypatch.setattr(job_changes, "today", lambda: TODAY)
    monkeypatch.setattr(job_changes, "_send", lambda db, emp, text: None)
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))


def events(db, emp):
    return (db.query(EmploymentEvent).filter(EmploymentEvent.employee_id == emp.id)
            .order_by(EmploymentEvent.effective_date, EmploymentEvent.id).all())


def live(db, emp):
    return eh.live_events(db, [emp.id], scoped=False).get(emp.id, [])


def joiner(db, name, joined=date(2025, 4, 1), fresh=False, **kw):
    """A person hired earlier (their hire recorded two days ago, so later changes are not part of joining)."""
    e = Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x",
                 join_date=datetime.combine(joined, datetime.min.time()), **kw)
    db.add(e)
    db.commit()
    if not fresh:
        db.query(EmploymentEvent).filter(EmploymentEvent.employee_id == e.id).update(
            {EmploymentEvent.recorded_at: datetime.utcnow() - timedelta(days=2)})
        db.commit()
    return e


# ─────────────────────────────────────────────────────────────── writers leave dated events

def test_hire_is_a_full_dated_event(db):
    emp = joiner(db, "Ravi", designation="Operator")
    [ev] = events(db, emp)
    assert ev.kind == "hire" and ev.source == "hire" and ev.effective_date == date(2025, 4, 1)
    assert ev.after["employment_type"] == "full_time" and ev.after["employment_status"] == "confirmed"
    assert ev.after["employed"] is True and ev.after["designation"] == "Operator"
    assert ev.after["entity_id"] is None or isinstance(ev.after["entity_id"], int)


def test_profile_edit_of_type_is_dated_today(db):
    hr = make_employee(db, "Hr", role="admin")
    emp = joiner(db, "Ravi")
    employees_router.update_employee(emp.id, EmployeeUpdate(employment_type="contract"), db=db, current_user=hr)
    ev = events(db, emp)[-1]
    assert (ev.kind, ev.effective_date, ev.source) == ("type", TODAY, "auto")
    assert ev.before == {"employment_type": "full_time"} and ev.after == {"employment_type": "contract"}


def test_expired_attribute_still_knows_the_value_before(db):
    emp = joiner(db, "Ravi", designation="Operator")
    db.expire(emp)
    emp.designation = "Fitter"
    db.commit()
    ev = events(db, emp)[-1]
    assert ev.before == {"designation": "Operator"} and ev.after == {"designation": "Fitter"}


def test_a_joiners_details_in_the_same_transaction_join_the_hire(db):
    """Import and Hire write the person first, then their department and manager: one hire entry."""
    dept = Department(name="Production")
    db.add(dept)
    db.commit()
    boss = make_employee(db, "Boss", role="manager")
    e = Employee(name="Ravi", email="ravi@example.test", hashed_password="x", join_date=datetime(2026, 6, 1))
    db.add(e)
    db.flush()
    e.department_id, e.department, e.reporting_manager_id = dept.id, "Production", boss.id
    e.employment_status = "probation"
    db.commit()
    [ev] = events(db, e)
    assert ev.kind == "hire" and ev.effective_date == date(2026, 6, 1)
    assert ev.after["department_id"] == dept.id and ev.after["reporting_manager_id"] == boss.id
    assert ev.after["employment_status"] == "probation"


def test_changes_within_a_day_of_the_hire_count_from_the_joining_day(db):
    """Add Employee starts probation in a second transaction: still from the joining day (a new joiner only)."""
    joined = datetime.utcnow().date() - timedelta(days=3)
    e = joiner(db, "Ravi", joined=joined, fresh=True)
    e.employment_status = "probation"
    db.commit()
    assert events(db, e)[-1].effective_date == joined
    old = joiner(db, "Imported", joined=date(2019, 4, 1), fresh=True)         # an import of long-serving staff
    old.employment_type = "contract"
    db.commit()
    assert events(db, old)[-1].effective_date == TODAY
    db.query(EmploymentEvent).filter(EmploymentEvent.employee_id == e.id).update(
        {EmploymentEvent.recorded_at: datetime.utcnow() - timedelta(days=2)})
    db.commit()
    e.designation = "Fitter"
    db.commit()
    latest = db.query(EmploymentEvent).filter(EmploymentEvent.employee_id == e.id).order_by(EmploymentEvent.id.desc()).first()
    assert latest.after == {"designation": "Fitter"} and latest.effective_date == TODAY


def test_joining_day_corrected_on_the_profile_moves_the_hire(db):
    e = joiner(db, "Ravi", joined=date(2026, 6, 1))
    e.join_date = datetime(2026, 5, 15)
    db.commit()
    evs = live(db, e)
    assert [x.effective_date for x in evs] == [date(2026, 5, 15)] and evs[0].source == "correction"
    assert eh.state_on(evs, date(2026, 5, 20))["employed"] is True


def test_intern_who_ended_leaves_the_day_after_the_internship(db):
    """An ended internship sets the status to exited and keeps the login 30 days: off the rolls at once."""
    e = joiner(db, "Ravi", employment_type="intern")
    from app.models.internship import Internship
    i = Internship(employee_id=e.id, track="intern", status="active", start_date=date(2025, 4, 1))
    db.add(i)
    db.commit()
    i.status, i.actual_end = "completed", date(2026, 10, 31)
    e.employment_status = "exited"
    db.commit()
    ev = events(db, e)[-1]
    assert (ev.kind, ev.effective_date, ev.after.get("employed")) == ("leave", date(2026, 11, 1), False)
    e.is_active = False                                   # 30 days later: the login goes
    db.commit()
    assert events(db, e)[-1].kind == "leave" and len([x for x in events(db, e) if x.kind == "leave"]) == 1


def test_deactivated_with_no_last_day_leaves_from_tomorrow(db):
    e = joiner(db, "Ravi")
    e.is_active = False
    db.commit()
    ev = events(db, e)[-1]
    assert (ev.kind, ev.effective_date) == ("leave", TODAY + timedelta(days=1))


def test_recorded_by_is_the_signed_in_person(db):
    hr = make_employee(db, "Hr", role="admin")
    e = joiner(db, "Ravi")
    db.info[eh.ACTOR] = hr.id
    e.designation = "Fitter"
    db.commit()
    assert events(db, e)[-1].recorded_by == hr.id
    db.info.pop(eh.ACTOR)


def test_setting_the_same_value_records_nothing(db):
    emp = joiner(db, "Ravi", designation="Operator")
    emp.designation = "Operator"
    emp.employment_type = "full_time"
    db.commit()
    assert len(events(db, emp)) == 1


def test_changes_in_one_transaction_make_one_event(db):
    emp = joiner(db, "Ravi")
    emp.designation = "Fitter"
    db.flush()
    emp.employment_type = "contract"
    db.flush()
    db.commit()
    evs = events(db, emp)
    assert len(evs) == 2 and evs[-1].after == {"designation": "Fitter", "employment_type": "contract"}


def test_back_dated_job_change_carries_its_date(db, monkeypatch):
    """E2: a transfer dated two months back is an event of that day, with the job change as its source."""
    monkeypatch.setattr(job_changes, "make_letter", lambda *a, **k: None)
    hr = make_employee(db, "Hr", role="admin")
    prod, qual = Department(name="Production"), Department(name="Quality")
    db.add_all([prod, qual])
    db.commit()
    emp = joiner(db, "Ravi", department_id=prod.id, department="Production")
    emp.designation = "Operator"                          # a later-dated entry of another field
    db.commit()
    jc = job_changes.propose(db, hr, emp, "transfer", date(2026, 9, 1), {"department": "Quality"}, "Line moved")
    other = make_employee(db, "Hr2", role="admin")
    job_changes.approve(db, other, jc)
    ev = db.query(EmploymentEvent).filter(EmploymentEvent.employee_id == emp.id).order_by(EmploymentEvent.id.desc()).first()
    assert ev.effective_date == date(2026, 9, 1) and ev.source == "job_change" and ev.ref_id == jc.id
    assert ev.after["department"] == "Quality"
    evs = live(db, emp)
    assert eh.state_on(evs, date(2026, 8, 31))["department"] == "Production"
    assert eh.state_on(evs, date(2026, 9, 1))["department"] == "Quality"
    assert eh.state_on(evs, TODAY) == {**eh.snapshot(db, emp)}             # today's values match the record
    line = db.query(AuditLog).filter(AuditLog.action == "job_change_applied").one()
    assert line.details["effective_date"] == "2026-09-01"


def test_back_dated_change_wins_over_an_older_later_dated_entry(db):
    emp = joiner(db, "Ravi")
    emp.employment_type = "contract"                      # today (10 Nov)
    db.commit()
    eh.dated(db, emp.id, date(2026, 9, 1), "job_change", "job_change", 99)
    emp.employment_type = "part_time"                     # written later, dated 1 Sep
    db.commit()
    evs = live(db, emp)
    assert eh.state_on(evs, date(2026, 8, 31))["employment_type"] == "full_time"
    assert eh.state_on(evs, date(2026, 9, 1))["employment_type"] == "part_time"
    assert eh.state_on(evs, TODAY)["employment_type"] == "part_time"


def test_cancelled_exit_overrides_a_leaving_dated_ahead(db):
    emp = joiner(db, "Ravi")
    emp.is_active, emp.employment_status, emp.last_working_day = False, "exited", date(2026, 11, 30)
    db.commit()                                           # End Access Now before the last day
    emp.is_active, emp.employment_status, emp.last_working_day = True, "confirmed", None
    db.commit()
    evs = live(db, emp)
    assert eh.state_on(evs, date(2026, 12, 5))["employed"] is True
    assert eh.reconcile(db) == 0


def test_exit_notice_then_leaving_the_day_after_the_last_day(db):
    emp = joiner(db, "Ravi")
    emp.employment_status, emp.last_working_day = "notice", date(2026, 11, 30)
    db.commit()
    assert events(db, emp)[-1].effective_date == TODAY and events(db, emp)[-1].source == "exit"
    emp.is_active, emp.employment_status = False, "exited"
    db.commit()
    ev = events(db, emp)[-1]
    assert (ev.kind, ev.effective_date) == ("leave", date(2026, 12, 1))
    evs = live(db, emp)
    assert eh.state_on(evs, date(2026, 11, 30))["employed"] is True          # on the rolls on the last day
    assert eh.state_at_end(evs, date(2026, 11, 30))["employed"] is False     # gone at the end of it


def test_rehire_is_dated_on_the_new_joining_day(db):
    emp = joiner(db, "Ravi")
    emp.is_active, emp.employment_status, emp.last_working_day = False, "exited", date(2026, 1, 31)
    db.commit()
    emp.is_active, emp.employment_status, emp.last_working_day = True, "confirmed", None
    emp.join_date = datetime(2026, 11, 3)
    db.commit()
    ev = events(db, emp)[-1]
    assert (ev.kind, ev.effective_date, ev.source) == ("rehire", date(2026, 11, 3), "hire")


def test_confirmation_is_dated_on_its_day(db):
    emp = joiner(db, "Ravi", employment_status="probation")
    emp.employment_status, emp.confirmed_on = "confirmed", date(2026, 10, 1)
    db.commit()
    ev = events(db, emp)[-1]
    assert (ev.kind, ev.effective_date, ev.source) == ("status", date(2026, 10, 1), "probation")


def test_a_site_move_records_the_company_too(db):
    a = LegalEntity(name="Shreeji India", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india", is_default=True)
    b = LegalEntity(name="Shreeji UAE", country="AE", currency="AED", timezone="Asia/Dubai", payroll_pack="uae")
    db.add_all([a, b])
    db.flush()
    db.query(Location).update({Location.entity_id: a.id})
    dubai = Location(name="Dubai", timezone="Asia/Dubai", is_active=True, entity_id=b.id)
    db.add(dubai)
    db.commit()
    emp = joiner(db, "Ravi")
    assert events(db, emp)[0].after["entity_id"] == a.id
    emp.location_id = dubai.id
    db.commit()
    ev = events(db, emp)[-1]
    assert ev.after == {"location_id": dubai.id, "entity_id": b.id} and ev.before["entity_id"] == a.id


def test_no_history_yet_starts_from_the_state_before(db):
    db.info[eh.OFF] = True
    emp = joiner(db, "Ravi", designation="Operator")
    db.info.pop(eh.OFF)
    emp.designation = "Fitter"
    db.commit()
    first, second = events(db, emp)
    assert first.kind == "hire" and first.after["designation"] == "Operator" and first.effective_date == date(2025, 4, 1)
    assert second.after == {"designation": "Fitter"}


# ─────────────────────────────────────────────────────────────── corrections and the daily check

def test_correction_keeps_the_old_entry_and_is_audited(db):
    hr = make_employee(db, "Hr", role="admin")
    emp = joiner(db, "Ravi")
    emp.employment_type = "contract"
    db.commit()
    ev = events(db, emp)[-1]
    with pytest.raises(HTTPException) as e:
        eh.correct(db, hr, ev, date(2026, 6, 1), None, "short")
    assert e.value.status_code == 422
    new = eh.correct(db, hr, ev, date(2026, 6, 1), None, "Contract signed in June, typed late")
    db.refresh(ev)
    assert ev.replaced_by_id == new.id and new.effective_date == date(2026, 6, 1) and new.source == "correction"
    evs = live(db, emp)
    assert eh.state_on(evs, date(2026, 5, 31))["employment_type"] == "full_time"
    assert eh.state_on(evs, date(2026, 6, 1))["employment_type"] == "contract"
    assert db.query(AuditLog).filter(AuditLog.action == "employment_history_corrected").count() == 1
    with pytest.raises(HTTPException) as e:
        eh.correct(db, hr, ev, date(2026, 7, 1), None, "Again on the replaced one")
    assert e.value.status_code == 409


def test_correction_that_changes_today_is_refused(db):
    hr = make_employee(db, "Hr", role="admin")
    emp = joiner(db, "Ravi")
    emp.employment_type = "contract"
    db.commit()
    ev = events(db, emp)[-1]
    with pytest.raises(HTTPException) as e:
        eh.correct(db, hr, ev, None, {"employment_type": "part_time"}, "It was part time really")
    assert e.value.status_code == 409 and e.value.detail["code"] == "changes_today"


def test_daily_check_records_a_change_made_by_raw_sql(db):
    emp = joiner(db, "Ravi")
    db.execute(text("UPDATE employees SET employment_type = 'contract' WHERE id = :i"), {"i": emp.id})
    db.commit()
    db.expire_all()
    assert eh.reconcile(db) == 1
    ev = events(db, emp)[-1]
    assert ev.source == "reconcile" and ev.after == {"employment_type": "contract"} and ev.effective_date == TODAY
    assert eh.reconcile(db) == 0


# ─────────────────────────────────────────────────────────────── stage history and days per stage

def _vacancy(db):
    from test_recruit_core import _vacancy as vacancy
    from app.services import recruit_core as rc
    v = vacancy(db)
    a, _ = rc.upsert_applicant(db, v.entity_id, name="Asha", phone="+919800000009", consent=True)
    db.commit()
    return v, a


def test_every_stage_change_is_kept(db):
    from app.models.recruit import Application
    from app.services import recruit_core
    v, a = _vacancy(db)
    app = Application(applicant_id=a.id, vacancy_id=v.id, entity_id=v.entity_id, applied_at=datetime(2026, 10, 1, 9))
    db.add(app)
    db.commit()
    app.stage_at = datetime(2026, 10, 3, 9)
    recruit_core.move(db, app, "screening", by=None)
    db.commit()
    rows = db.query(ApplicationStageEvent).filter(ApplicationStageEvent.application_id == app.id).order_by(
        ApplicationStageEvent.id).all()
    assert [(r.from_stage, r.to_stage) for r in rows] == [(None, "applied"), ("applied", "screening")]
    assert rows[0].at == datetime(2026, 10, 1, 9)


def test_days_per_stage_and_partial_left_out(db):
    from app.models.recruit import Application
    v, a = _vacancy(db)
    from app.services import recruit_core as rc
    b, _ = rc.upsert_applicant(db, v.entity_id, name="Bina", phone="+919800000010", consent=True)
    db.commit()
    one = Application(applicant_id=a.id, vacancy_id=v.id, entity_id=v.entity_id, applied_at=datetime(2026, 10, 1))
    two = Application(applicant_id=b.id, vacancy_id=v.id, entity_id=v.entity_id, applied_at=datetime(2026, 10, 1))
    db.add_all([one, two])
    db.commit()
    for app, plan in ((one, [("screening", datetime(2026, 10, 3)), ("interview", datetime(2026, 10, 7))]),
                      (two, [("screening", datetime(2026, 10, 5))])):
        for stage, at in plan:
            app.stage, app.stage_at = stage, at
            db.commit()
    db.add(ApplicationStageEvent(application_id=two.id, from_stage="screening", to_stage="hr_review",
                                 at=datetime(2026, 10, 6), source="partial"))
    db.commit()
    out = recruit_stage_history.stage_times(db, frm=date(2026, 10, 1), to=date(2026, 10, 31),
                                            now=datetime(2026, 10, 10))
    stages = {s["stage"]: s for s in out["summary"]["stages"]}
    assert stages["applied"]["count"] == 1 and stages["applied"]["average"] == 2.0
    assert stages["screening"]["average"] == 4.0
    assert stages["interview"]["still_in"] == 1 and stages["interview"]["still_average"] == 3.0
    assert out["summary"]["left_out"] == 1


# ─────────────────────────────────────────────────────────────── the migration's rebuild helpers

def _migration():
    f = Path(__file__).parent.parent / "alembic" / "versions" / "9f6c59c97811_succession_workforce_p8.py"
    spec = importlib.util.spec_from_file_location("p8_migration", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fold(rows):
    s = {}
    for r in rows:
        s.update(r["after"])
    return s


def test_rebuild_walks_job_changes_back_and_dates_status():
    m = _migration()
    emp = {"id": 1, "join_date": datetime(2024, 1, 15), "is_active": False, "employment_type": "full_time",
           "employment_status": "exited", "last_working_day": date(2026, 6, 30), "confirmed_on": date(2024, 7, 15),
           "location_id": 1, "division_id": None, "department_id": 2, "department": "Quality",
           "designation": "Lead", "grade_id": None, "reporting_manager_id": None}
    changes = [{"id": 9, "kind": "transfer", "effective_date": date(2025, 3, 1),
                "before": {"department": "Production"}, "after": {"department": "Quality"}},
               {"id": 10, "kind": "promotion", "effective_date": date(2025, 9, 1),
                "before": {"designation": "Operator"}, "after": {"designation": "Lead"}}]
    exits = [{"id": 4, "status": "completed", "last_day": date(2026, 6, 30), "hr_at": datetime(2026, 5, 20),
              "confidential": False, "released_at": None}]
    rows = m.employment_events(emp, changes, exits, [], (None, None), date(2026, 11, 10),
                               {"Production": 1, "Quality": 2}, lambda loc: 7)
    hire = rows[0]
    assert hire["effective_date"] == date(2024, 1, 15) and hire["after"]["department"] == "Production"
    assert hire["after"]["designation"] == "Operator" and hire["after"]["employment_status"] == "probation"
    kinds = [(r["kind"], r["effective_date"]) for r in rows]
    assert ("status", date(2024, 7, 15)) in kinds and ("status", date(2026, 5, 20)) in kinds
    assert kinds[-1] == ("leave", date(2026, 7, 1))
    final = _fold(rows)
    assert final["employed"] is False and final["department_id"] == 2 and final["designation"] == "Lead"


def test_rebuild_gives_earlier_stints_from_rehires_and_flags_unknown_days():
    m = _migration()
    emp = {"id": 2, "join_date": datetime(2026, 3, 1), "is_active": True, "employment_type": "full_time",
           "employment_status": "confirmed", "last_working_day": None, "confirmed_on": date(2026, 3, 1),
           "location_id": None, "division_id": None, "department_id": None, "department": None,
           "designation": "Fitter", "grade_id": None, "reporting_manager_id": None}
    changes = [{"id": 3, "kind": "rehire", "effective_date": date(2026, 3, 1),
                "before": {"join_date": "2023-01-01", "last_working_day": "2025-06-30", "designation": "Helper"},
                "after": {"join_date": "2026-03-01", "designation": "Fitter"}}]
    rows = m.employment_events(emp, changes, [], [], (None, None), date(2026, 11, 10), {}, lambda loc: 7)
    kinds = [(r["kind"], r["effective_date"]) for r in rows]
    assert kinds[:3] == [("hire", date(2023, 1, 1)), ("leave", date(2025, 7, 1)), ("rehire", date(2026, 3, 1))]
    assert rows[0]["after"]["designation"] == "Helper" and _fold(rows)["designation"] == "Fitter"
    gone = {**emp, "is_active": False, "employment_status": "confirmed", "join_date": datetime(2026, 3, 1)}
    rows = m.employment_events(gone, [], [], [], (date(2026, 3, 2), date(2026, 8, 14)), date(2026, 11, 10), {},
                               lambda loc: 7)
    assert rows[-1]["kind"] == "leave" and rows[-1]["effective_date"] == date(2026, 8, 15)
    assert rows[-1]["note"].startswith("No known last working day")


def test_rebuild_stage_history_from_audit_lines():
    m = _migration()
    app = {"id": 5, "stage": "interview", "applied_at": datetime(2026, 10, 1), "stage_at": datetime(2026, 10, 9)}
    audits = [{"at": datetime(2026, 10, 3), "from": "applied", "to": "screening"},
              {"at": datetime(2026, 10, 9), "from": "screening", "to": "interview"}]
    rows = m.stage_events(app, audits)
    assert [(r["from_stage"], r["to_stage"], r["source"]) for r in rows] == [
        (None, "applied", "backfill"), ("applied", "screening", "backfill"), ("screening", "interview", "backfill")]
    assert m.stage_events(app, [])[0]["source"] == "partial"
    fresh = {**app, "stage": "applied", "stage_at": app["applied_at"]}
    assert m.stage_events(fresh, []) == [{"from_stage": None, "to_stage": "applied", "at": datetime(2026, 10, 1),
                                          "source": "backfill"}]
