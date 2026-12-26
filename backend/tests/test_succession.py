"""§74 (§66 phase 8): succession planning: roles and slates with gaps (S1), the talent review's 9-box as input only
(S2), who may see what (S6, N1), a successor who leaves (E1), nothing personal in a slate (N2), proposals, the Inbox,
retention.

    pytest tests/test_succession.py -v
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.employee import Employee
from app.models.hr_access_role import HRAccessRole
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.performance import SCALE_5, ReviewCycle, ReviewForm, ReviewTemplate
from app.models.succession import CriticalRole, Successor
from app.services import location_service
from app.services import succession as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(timezone.utc))


@pytest.fixture
def org(db):
    ent = LegalEntity(name="Shreeji India", country="IN", currency="INR", timezone="Asia/Kolkata",
                      payroll_pack="india", is_default=True)
    db.add(ent)
    db.flush()
    db.query(Location).update({Location.entity_id: ent.id})
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hr2", role="admin")
    boss = make_employee(db, "Boss", role="manager")             # heads Production
    other = make_employee(db, "Other", role="manager")           # heads Quality
    line = make_employee(db, "Line", role="manager")             # the holder's line manager
    prod, qual = Department(name="Production", head_id=boss.id), Department(name="Quality", head_id=other.id)
    db.add_all([prod, qual])
    db.commit()
    holder = make_employee(db, "Holder", manager=line)
    holder.department_id, holder.department, holder.designation = prod.id, "Production", "Plant Head"
    holder.date_of_birth = date(1966, 12, 1)                     # retires (60) within the year
    asha, bina, emp = make_employee(db, "Asha"), make_employee(db, "Bina"), make_employee(db, "Emp")
    db.commit()
    return {"ent": ent, "hr": hr, "hr2": hr2, "boss": boss, "other": other, "line": line, "prod": prod,
            "qual": qual, "holder": holder, "asha": asha, "bina": bina, "emp": emp}


def plant_head(db, o):
    return svc.save_role(db, o["hr"], {"entity_id": o["ent"].id, "title": "Plant Head", "department_id": o["prod"].id,
                                       "holder_id": o["holder"].id, "impact": "high", "risk": "medium"})


def keys(obj):
    if isinstance(obj, dict):
        return set(obj) | set().union(*(keys(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(keys(v) for v in obj)) if obj else set()
    return set()


# ─────────────────────────────────────────────────────────────── S1: the succession view

def test_slate_lists_role_holder_successors_readiness_and_gaps(db, org):
    r = plant_head(db, org)
    svc.add_successor(db, org["hr"], r, org["asha"].id, "1_2_years")
    svc.add_successor(db, org["hr"], r, org["bina"].id, "3_plus_years")
    v = svc.role(db, org["hr"], r.id)
    assert v["title"] == "Plant Head" and v["holder"]["name"] == "Holder" and v["department"] == "Production"
    assert [(s["employee"]["name"], s["readiness_label"]) for s in v["successors"]] == [("Asha", "1-2 Years"),
                                                                                        ("Bina", "3+ Years")]
    codes = {g["code"] for g in v["gaps"]}
    assert "no_ready_now" in codes and "holder_leaving" in codes                 # retirement due
    assert any("Retirement due" in f for f in v["holder_facts"])
    vacant = svc.save_role(db, org["hr"], {"entity_id": org["ent"].id, "title": "Quality Head",
                                           "department_id": org["qual"].id})
    codes = {g["code"] for g in svc.role(db, org["hr"], vacant.id)["gaps"]}
    assert {"vacant", "no_successor"} <= codes
    summary = svc.summary(db, org["hr"])
    assert summary["roles"] == 2 and summary["with_successor"] == 1 and summary["with_ready_now"] == 0


def test_slate_rules(db, org):
    r = plant_head(db, org)
    with pytest.raises(HTTPException) as e:
        svc.add_successor(db, org["hr"], r, org["holder"].id, "ready_now")
    assert e.value.status_code == 409 and e.value.detail["code"] == "holder_not_successor"
    svc.add_successor(db, org["hr"], r, org["asha"].id, "ready_now")
    with pytest.raises(HTTPException) as e:
        svc.add_successor(db, org["hr"], r, org["asha"].id, "ready_now")
    assert e.value.detail["code"] == "already_on_slate"
    with pytest.raises(HTTPException) as e:
        svc.add_successor(db, org["hr"], r, org["bina"].id, "soon")
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        svc.add_successor(db, org["hr"], r, org["hr"].id, "ready_now")
    assert e.value.status_code == 403 and e.value.detail["code"] == "own_place"
    with pytest.raises(HTTPException) as e:
        svc.save_role(db, org["hr"], {"entity_id": org["ent"].id, "title": "X", "risk": "high"})
    assert e.value.status_code == 422                                            # high risk needs a reason


# ─────────────────────────────────────────────────────────────── E1: a successor leaves

def test_successor_who_leaves_shows_the_gap(db, org):
    r = plant_head(db, org)
    svc.add_successor(db, org["hr"], r, org["asha"].id, "ready_now")
    assert {"no_ready_now", "no_successor"}.isdisjoint({g["code"] for g in svc.role(db, org["hr"], r.id)["gaps"]})
    org["asha"].is_active, org["asha"].last_working_day = False, date(2026, 11, 3)
    db.commit()
    v = svc.role(db, org["hr"], r.id)
    assert v["successors"][0]["flag"] == "Left on 03 Nov 2026"
    codes = {g["code"] for g in v["gaps"]}
    assert {"successor_left", "no_successor"} <= codes


# ─────────────────────────────────────────────────────────────── S6 and N1: who may see what

def test_manager_of_another_department_gets_403(db, org):
    r = plant_head(db, org)
    for fn in (lambda: svc.role(db, org["other"], r.id),
               lambda: svc.add_successor(db, org["other"], r, org["bina"].id, "ready_now", "Strong on the line")):
        with pytest.raises(HTTPException) as e:
            fn()
        assert e.value.status_code == 403 and e.value.detail["code"] == "not_your_role"
    assert svc.roles(db, org["other"])["roles"] == []


def test_department_head_and_line_manager_propose_hr_decides(db, org):
    r = plant_head(db, org)
    for who in ("boss", "line"):
        assert svc.role(db, org[who], r.id)["title"] == "Plant Head"
    with pytest.raises(HTTPException) as e:
        svc.add_successor(db, org["boss"], r, org["asha"].id, "ready_now")      # a proposal needs a reason
    assert e.value.status_code == 422
    s = svc.add_successor(db, org["boss"], r, org["asha"].id, "ready_now", "Runs the night shift well")
    assert s.status == "proposed"
    items = svc.inbox_items(db, org["hr"])
    assert [i["kind"] for i in items] == ["successor_proposed"] and items[0]["link"] == f"/succession/roles/{r.id}"
    with pytest.raises(HTTPException) as e:
        svc.accept(db, org["boss"], s.id)                                        # managers do not decide
    assert e.value.status_code == 403
    svc.accept(db, org["hr"], s.id, "1_2_years")
    db.refresh(s)
    assert (s.status, s.readiness) == ("approved", "1_2_years")
    assert svc.inbox_items(db, org["hr"]) == []
    assert "9-box" not in str(svc.role(db, org["boss"], r.id)) and "input" not in svc.role(db, org["boss"], r.id)


def test_nobody_sees_their_own_place(db, org):
    """A manager who holds the role, or is on its slate, does not see it (the requirement: never their own status)."""
    org["prod"].head_id = org["holder"].id
    org["holder"].role = "manager"
    db.commit()
    r = plant_head(db, org)
    with pytest.raises(HTTPException) as e:
        svc.role(db, org["holder"], r.id)
    assert e.value.status_code == 403
    org["boss"].role = "manager"
    org["prod"].head_id = org["boss"].id
    db.commit()
    svc.add_successor(db, org["hr"], r, org["line"].id, "ready_now")             # the line manager is a successor
    with pytest.raises(HTTPException):
        svc.role(db, org["line"], r.id)
    assert svc.can_open(db, org["line"])["open"] is False
    assert svc.can_open(db, org["boss"])["open"] is True
    assert svc.can_open(db, org["emp"])["open"] is False


def test_hr_sub_roles_and_custom_roles(db, org):
    r = plant_head(db, org)
    for sub in ("assistant", "payroll", "auditor"):
        u = make_employee(db, f"Sub{sub}", role="admin")
        u.hr_role = sub
        db.commit()
        with pytest.raises(HTTPException):
            svc.role(db, u, r.id)
        with pytest.raises(HTTPException):
            svc.summary(db, u)
    none = HRAccessRole(name="Recruiter", areas={"hiring": "change"}, switches={})
    view = HRAccessRole(name="Talent Viewer", areas={"succession": "view"}, switches={})
    change = HRAccessRole(name="Talent Lead", areas={"succession": "change"}, switches={})
    db.add_all([none, view, change])
    db.commit()
    users = {}
    for role in (none, view, change):
        u = make_employee(db, role.name.replace(" ", ""), role="admin")
        u.hr_access_role_id = role.id
        users[role.name] = u
    db.commit()
    with pytest.raises(HTTPException):
        svc.role(db, users["Recruiter"], r.id)
    assert svc.role(db, users["Talent Viewer"], r.id)["can"] == {"manage": False, "propose": False}
    with pytest.raises(HTTPException):
        svc.add_successor(db, users["Talent Viewer"], r, org["asha"].id, "ready_now")
    svc.add_successor(db, users["Talent Lead"], r, org["asha"].id, "ready_now")


def test_views_are_audited_with_ids_only(db, org):
    r = plant_head(db, org)
    svc.add_successor(db, org["hr"], r, org["asha"].id, "ready_now", development="Plant budget")
    svc.role(db, org["hr"], r.id)
    seen = db.query(AuditLog).filter(AuditLog.action == "succession_viewed").all()
    assert seen and seen[-1].details["role_id"] == r.id
    added = db.query(AuditLog).filter(AuditLog.action == "successor_added").one()
    assert "readiness" not in added.details and "employee_id" not in added.details


def test_no_personal_data_in_slates_or_search(db, org):
    """N2: nothing a readiness could be read from: no date of birth, age, gender, nationality."""
    r = plant_head(db, org)
    org["asha"].gender, org["asha"].nationality, org["asha"].date_of_birth = "female", "IN", date(1990, 1, 1)
    db.commit()
    svc.add_successor(db, org["hr"], r, org["asha"].id, "ready_now")
    found = keys(svc.role(db, org["hr"], r.id)) | keys(svc.people(db, org["hr"], "Ash"))
    assert not found & {"date_of_birth", "age", "gender", "nationality", "marital_status"}
    assert "Retirement due" not in str(svc.role(db, org["boss"], r.id))          # managers: no retirement fact


# ─────────────────────────────────────────────────────────────── S2: the talent review

def _cycle(db, org, name, end, potential, rating):
    t = db.query(ReviewTemplate).first()
    if t is None:
        t = ReviewTemplate(name="Staff", kind="staff", scale=SCALE_5, competencies=[], questions=[])
        db.add(t)
        db.flush()
    c = ReviewCycle(name=name, period_start=end - timedelta(days=364), period_end=end, template_id=t.id,
                    manager_due=end, status="released")
    db.add(c)
    db.flush()
    db.add(ReviewForm(cycle_id=c.id, employee_id=org["asha"].id, template_id=t.id, status="released",
                      potential=potential, final_rating=rating))
    db.commit()
    return c


def test_talent_review_shows_the_9_box_as_input_only(db, org):
    r = plant_head(db, org)
    s = svc.add_successor(db, org["hr"], r, org["asha"].id, "3_plus_years")
    _cycle(db, org, "FY 2025", date(2026, 3, 31), "high", 5)
    rv = svc.create_review(db, org["hr"], {"name": "Plant review", "department_ids": [org["prod"].id]})
    v = svc.review_view(db, org["hr"], rv.id)
    box = v["roles"][0]["input"]["successors"][str(s.id)]
    assert box["box"] == "high-high" and box["cycle"] == "FY 2025"
    assert v["roles"][0]["successors"][0]["readiness"] == "3_plus_years"         # not copied from the 9-box
    svc.decide(db, org["hr"], rv.id, {"role_id": r.id, "kind": "readiness", "successor_id": s.id,
                                      "to": "1_2_years", "note": "Agreed in the review"})
    db.refresh(s)
    assert s.readiness == "1_2_years"
    _cycle(db, org, "FY 2026", date(2026, 10, 31), "medium", 3)                 # a newer cycle: new input only
    rv2 = svc.create_review(db, org["hr"], {"name": "Next review", "department_ids": [org["prod"].id]})
    v2 = svc.review_view(db, org["hr"], rv2.id)
    assert v2["roles"][0]["input"]["successors"][str(s.id)]["box"] == "medium-medium"
    db.refresh(s)
    assert s.readiness == "1_2_years"
    assert [d["kind"] for d in svc.review_view(db, org["hr"], rv.id)["decisions"]] == ["readiness"]
    svc.close_review(db, org["hr"], rv.id)
    with pytest.raises(HTTPException) as e:
        svc.decide(db, org["hr"], rv.id, {"role_id": r.id, "kind": "note", "note": "Late note"})
    assert e.value.detail["code"] == "review_closed"
    name, data = svc.minutes_book(db, org["hr"], rv.id)
    assert name == "Plant review" and data[:2] == b"PK"


def test_input_needs_performance_access(db, org):
    r = plant_head(db, org)
    svc.add_successor(db, org["hr"], r, org["asha"].id, "ready_now")
    _cycle(db, org, "FY 2025", date(2026, 3, 31), "high", 5)
    lead = HRAccessRole(name="Talent Lead", areas={"succession": "change"}, switches={})
    db.add(lead)
    db.commit()
    u = make_employee(db, "TalentLead", role="admin")
    u.hr_access_role_id = lead.id
    db.commit()
    rv = svc.create_review(db, u, {"name": "Review", "department_ids": [org["prod"].id]})
    v = svc.review_view(db, u, rv.id)
    assert v["input_shown"] is False and v["roles"][0]["input"] is None


# ─────────────────────────────────────────────────────────────── retention

def test_anonymised_person_leaves_every_slate(db, org):
    r = plant_head(db, org)
    svc.add_successor(db, org["hr"], r, org["asha"].id, "ready_now")
    assert svc.on_anonymised(db, org["asha"].id) == 1
    svc.on_anonymised(db, org["holder"].id)
    db.commit()
    db.expire_all()
    assert db.query(Successor).count() == 0 and db.get(CriticalRole, r.id).holder_id is None
