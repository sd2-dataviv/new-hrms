"""48 B3 to B10: timesheet batch, pre-boarding at a Button site, hand-over by journey owners, the office exit list,
more joiner codes, PF wages, real times on the joiner timeline, e-sign copies.

    pytest tests/test_workflow_fixes_48.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.dependencies import get_current_user
from app.models.candidate import Candidate, CandidateLink
from app.models.location import Location
from app.services import candidates as cand
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def joiner(db, method="face"):
    site = Location(name=f"Site {method}", timezone="Asia/Kolkata", punch_method=method)
    db.add(site)
    db.flush()
    c = Candidate(name="Ravi Kumar", phone="+919876500001", location_id=site.id, designation="Engineer",
                  pay_basis="daily", pay_rate=650, joining_date=TODAY + timedelta(days=10), status="accepted")
    db.add(c)
    db.commit()
    return c


def test_b3_the_rest_are_signed_and_the_own_row_comes_back(db):
    from app.routers import timesheets
    hr, other, a = make_employee(db, "Hr", role="admin"), make_employee(db, "Hr2", role="admin"), make_employee(db, "Asha")
    api = _api(db, timesheets.router)
    api.dependency_overrides[get_current_user] = lambda: hr
    cl = TestClient(api)
    last = TODAY.replace(day=1) - timedelta(days=1)
    q = {"year": last.year, "month": last.month}
    rows = cl.get("/api/timesheets", params=q).json()["rows"]
    assert {r["name"]: r["can_sign"] for r in rows if r["name"] in ("Hr", "Asha")} == {"Hr": False, "Asha": True}
    r = cl.post("/api/timesheets/sign", json={**q, "employee_ids": [hr.id, a.id]})
    assert r.status_code == 200, r.text
    assert r.json()["signed"] == 1 and [(s["name"], s["reason"]) for s in r.json()["skipped"]] == \
        [("Hr", "Another HR person decides your own timesheet")]
    assert cl.post("/api/timesheets/sign", json={**q, "employee_ids": [hr.id]}).status_code == 403     # nobody else in it
    other.is_active = False                                                      # the only HR: may sign their own
    db.commit()
    assert next(r for r in cl.get("/api/timesheets", params=q).json()["rows"] if r["name"] == "Hr")["can_sign"] is True


def test_b4_no_face_photos_where_people_punch_by_button(db):
    from app.services import preboarding as pre
    assert "faces" in pre.enabled(db, joiner(db)) and "faces" in pre.enabled(db)
    c = joiner(db, "button")
    assert "faces" not in pre.enabled(db, c) and "documents" in pre.enabled(db, c)
    assert "faces" not in pre.missing(db, c, pre.get(db, c))
    assert not any("Face" in t for t in pre.readiness(db, c)["todo"])
    with pytest.raises(HTTPException) as e:
        pre.add_file(db, c, "face", 1, "f.jpg", b"\xff\xd8\xff")
    assert e.value.status_code == 409


def test_b5_a_journey_owner_hands_over_their_own_categories(db):
    from app.models.asset import Asset
    from app.models.journey import JourneyOwner
    from app.services import assets
    it, p = make_employee(db, "Ivan"), make_employee(db, "Asha")
    cats = {c.name: c for c in assets.categories(db)}
    lap = Asset(tag="LAP-1", name="Laptop", category_id=cats["Laptop"].id, status="in_stock", condition="good")
    uni = Asset(tag="UNI-1", name="Uniform", category_id=cats["Uniform set"].id, status="in_stock", condition="good")
    db.add_all([lap, uni, JourneyOwner(owner="it", person_id=it.id)])
    db.commit()
    assert [a.tag for a in assets.to_hand(db, it)] == ["LAP-1"] and assets.to_hand(db, p) == []
    with pytest.raises(HTTPException):                                           # outside a step: the category's owners only
        assets.assign(db, it, lap, p.id)
    with pytest.raises(HTTPException):                                           # not theirs
        assets.assign(db, it, uni, p.id, step=True)
    assert assets.assign(db, it, lap, p.id, step=True).holder_id == p.id


def test_b6_offices_get_their_own_exit_list(db):
    from app.models.journey import JourneyTemplate
    from app.services import exits, journeys
    exits.seed_exit_template(db)
    exits.seed_exit_template(db)
    db.commit()
    tpl = {t.name: t for t in db.query(JourneyTemplate).filter_by(kind="exit")}
    assert len(tpl) == 2 and tpl[exits.OFFICE_EXIT].is_active
    it = " ".join(s.title for s in tpl[exits.OFFICE_EXIT].steps)
    assert all(w in it for w in ("email", "Slack", "GitHub", "cloud", "VPN", "wipe")) and "PPE" not in it
    e = make_employee(db, "Asha")
    # a site nobody marked keeps the factory list (PPE, locker)
    for punch, factory, want in (("button", False, exits.OFFICE_EXIT), ("button", True, "Exit clearance"),
                                 ("face", False, "Exit clearance")):
        site = Location(name=f"S{punch}{factory}", timezone="Asia/Kolkata", is_factory=factory, punch_method=punch)
        db.add(site)
        db.flush()
        e.location_id = site.id
        db.commit()
        assert journeys.pick_template(db, "exit", e).name == want


def test_b6_a_companys_own_exit_list_is_not_replaced(db):
    from app.models.app_setting import AppSetting
    from app.models.journey import JourneyStep, JourneyTemplate
    from app.services import exits
    t = JourneyTemplate(kind="exit", name="Ours", conditions={})
    t.steps = [JourneyStep(sort=10, title="Our own step", owner="hr", type="checklist", required=True, offset_days=0, config={})]
    db.add_all([t, AppSetting(key=exits.EXIT_TEMPLATE_FLAG, value="true")])
    db.commit()
    exits.seed_exit_template(db)
    assert {x.name: x.is_active for x in db.query(JourneyTemplate).filter_by(kind="exit")} == \
        {"Ours": True, exits.OFFICE_EXIT: False}


def link(db, c, **kw):
    l = CandidateLink(candidate_id=c.id, purpose="preboarding", token_sha256=f"x{c.id}", expires_at=datetime.utcnow() + timedelta(days=5),
                      **kw)
    db.add(l)
    db.commit()
    return l


def test_b7_hr_allows_more_codes(db):
    from app.models.audit_log import AuditLog
    from app.routers import candidates as routes
    hr, c = make_employee(db, "Hr", role="admin"), joiner(db)
    l = link(db, c, otp_sends=[datetime.utcnow().timestamp()] * 5, otp_sha256="secret")
    api = _api(db, routes.router)
    api.dependency_overrides[get_current_user] = lambda: hr
    cl = TestClient(api)
    assert cl.get(f"/api/candidates/{c.id}").json()["codes"] == {"used": 5, "limit": 5, "blocked": True}
    r = cl.post(f"/api/candidates/{c.id}/allow-codes")
    assert r.json() == {"used": 0, "limit": 5, "blocked": False}
    db.refresh(l)
    assert l.otp_sends == [] and db.query(AuditLog).filter_by(action="joiner_codes_allowed").count() == 1
    assert cl.post(f"/api/candidates/{c.id}/allow-codes").status_code == 409


def test_b9_real_times_on_the_timeline(db):
    from app.models.audit_log import AuditLog
    from app.services import preboarding as pre
    c, e = joiner(db), make_employee(db, "Ravi")
    assert cand.times_of(db, c) == {"preboarding": None, "ready": None, "hired": None}
    start, ready, hired = datetime(2026, 12, 1, 9), datetime(2026, 12, 3, 10), datetime(2026, 12, 5, 0, 5)
    link(db, c, created_at=start)
    pre.get(db, c).ready_at = ready
    c.status, c.employee_id = "hired", e.id
    db.add(AuditLog(action="employee_hired", resource_type="employee", resource_id=str(e.id), timestamp=hired,
                    details={"candidate_id": c.id}))
    db.commit()
    assert cand.times_of(db, c) == {"preboarding": start.isoformat(), "ready": ready.isoformat(), "hired": hired.isoformat()}


def test_b10_a_copy_is_sent_not_pending():
    from types import SimpleNamespace as N

    from app.services import esign
    base = dict(id=1, position=1, role="copy", party="outside", name="A", status="pending", employee_id=None, candidate_id=None,
                payee_id=None, signed_at=None, decline_reason=None, boxes=[], phone=None, email="a@example.test")
    def st(status, download=True, **kw):
        return esign.signer_view(N(**{**base, **kw}, request=N(status=status, signer_download=download)))["status"]
    assert st("sent") == "copy_later" and st("completed") == "copy_sent"
    assert st("completed", download=False) == "copy_kept" and st("completed", email=None) == "copy_kept"
    assert st("sent", role="signer") == "pending"
