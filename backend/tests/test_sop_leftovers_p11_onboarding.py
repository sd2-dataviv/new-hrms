"""§77 (§66 phase 11): onboarding and records leftovers: policies on the join link, an earlier probation reminder,
document review dates and per-category settings.

    pytest tests/test_sop_leftovers_p11_onboarding.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.dependencies import get_current_user
from app.models.hr_policy import HRPolicy, PolicyAck
from app.models.notification import Notification
from app.models.org import EmployeeIdDocument
from app.models.probation import ProbationPolicy
from app.routers import org as org_routes
from app.routers import preboarding as pre_routes
from app.routers import vault as vault_routes
from app.services import candidates as cands
from app.services import joiner_policies, vault
from app.services import preboarding as pre
from app.services import probation
from test_file_links_48 import _api
from test_preboarding import setup as joiner
from test_probation import people
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
PDF = b"%PDF-1.4 policy"


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    from app.routers import documents
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))
    monkeypatch.setattr(vault, "_whatsapp", lambda db, emp, text: None)


def policy(db, name, ack=True, published=True, audience=None, file=False) -> HRPolicy:
    p = HRPolicy(policy_name=name, category="general", description=f"{name}: what it says.", require_ack=ack,
                 version=1 if published else 0, published_at=datetime.utcnow() if published else None,
                 audience=audience)
    if file:
        p.file_stored, p.file_name = vault.store("policy", "rules.pdf", PDF)["stored"], "rules.pdf"
    db.add(p)
    db.commit()
    return p


def join_api(db, c):
    token = cands.new_link(db, c, "preboarding", None, datetime.utcnow() + timedelta(days=5))
    db.commit()
    session = cands.session_for(cands.link(db, token, "preboarding"))
    api = TestClient(_api(db, pre_routes.public))
    return api, f"/api/public/join/{token}", {"X-Link-Session": session}


# ─────────────────────────────────────────────────────────────── O1 policies on the join link

def test_the_joiner_reads_and_accepts_policies_that_fit_them(db):
    hr, boss, c = joiner(db)
    conduct = policy(db, "Code of Conduct", file=True)
    policy(db, "Canteen Rules", ack=False)                                    # no acknowledgement asked
    policy(db, "Draft Policy", published=False)
    policy(db, "Other Site Rules", audience={"locations": [c.location_id + 100]})
    api, url, s = join_api(db, c)
    assert api.get(f"{url}/form").status_code in (401, 403)                   # the session is needed
    form = api.get(f"{url}/form", headers=s).json()
    assert [p["name"] for p in form["policies"]] == ["Code of Conduct"]
    assert form["policies"][0]["acknowledged_at"] is None and form["policies"][0]["has_file"] is True
    assert api.get(f"{url}/policies/{conduct.id}/file").status_code in (401, 403)
    r = api.get(f"{url}/policies/{conduct.id}/file", headers=s)
    assert r.status_code == 200 and r.content == PDF
    r = api.post(f"{url}/policies/{conduct.id}/ack", headers=s)
    assert r.status_code == 200, r.text
    first = r.json()["acknowledged_at"]
    assert first and api.post(f"{url}/policies/{conduct.id}/ack", headers=s).json()["acknowledged_at"] == first
    assert joiner_policies.summary(db, c) == {"total": 1, "acknowledged": 1}
    canteen = db.query(HRPolicy).filter_by(policy_name="Canteen Rules").one()
    assert api.post(f"{url}/policies/{canteen.id}/ack", headers=s).status_code == 404
    conduct.version = 2                                                       # a new version: asked again
    db.commit()
    assert joiner_policies.summary(db, c) == {"total": 1, "acknowledged": 0}
    assert pre.readiness(db, c)["ready"] is False                             # never the reason it is not ready
    assert not any("polic" in t.lower() for t in pre.readiness(db, c)["todo"])


def test_acceptances_become_the_employees_acknowledgements_on_day_one(db):
    hr, boss, c = joiner(db)
    conduct, safety = policy(db, "Code of Conduct"), policy(db, "Safety Rules")
    joiner_policies.acknowledge(db, c, conduct.id, ip="10.0.0.9")
    joiner_policies.acknowledge(db, c, safety.id)
    safety.version = 2                                                        # changed after they accepted it
    db.commit()
    emp = make_employee(db, "Ravi Kumar")
    assert joiner_policies.at_hire(db, c, emp) == 1
    db.commit()
    ack = db.query(PolicyAck).filter_by(employee_id=emp.id).one()
    assert (ack.policy_id, ack.version, ack.ip, ack.device) == (conduct.id, 1, "10.0.0.9", "join link")
    assert joiner_policies.at_hire(db, c, emp) == 0                           # once


def test_the_policies_step_can_be_switched_off(db):
    hr, boss, c = joiner(db)
    policy(db, "Code of Conduct")
    pre.save_settings(db, {"policies": False})
    assert joiner_policies.for_candidate(db, c) == [] and pre.settings_of(db)["policies"] is False
    pre.save_settings(db, {"policies": True})
    assert len(joiner_policies.for_candidate(db, c)) == 1


# ─────────────────────────────────────────────────────────────── O2 the earlier probation reminder

def test_the_manager_hears_of_the_decision_early_once(db):
    hr, boss, big, ent, ravi = people(db)
    db.add(ProbationPolicy(entity_id=ent.id, length_days=90, checkin_days=[30], max_extension_days=30, notice_days=7,
                           early_reminder_days=14))
    db.commit()
    rows = probation.start(db, ravi)
    decision = next(r for r in rows if r.kind == "decision")
    decision.due_date = TODAY + timedelta(days=20)
    db.commit()
    assert probation.run_daily(db)["early"] == 0                              # 20 days out: not yet
    decision.due_date = TODAY + timedelta(days=14)
    db.commit()
    assert probation.run_daily(db)["early"] == 1
    told = [n.employee_id for n in db.query(Notification).filter(Notification.title == "Probation decision coming up")]
    assert told == [boss.id]
    assert probation.run_daily(db)["early"] == 0                              # once


def test_no_early_reminder_when_the_policy_has_none(db):
    hr, boss, big, ent, ravi = people(db)
    rows = probation.start(db, ravi)
    next(r for r in rows if r.kind == "decision").due_date = TODAY + timedelta(days=3)
    db.commit()
    assert probation.run_daily(db)["early"] == 0
    assert probation.policy_view(probation.policy_for(db, ravi))["early_reminder_days"] in (0, None)


# ─────────────────────────────────────────────────────────────── O3 document review and categories

def hr_api(db, user, *routers):
    api = _api(db, *routers)
    api.dependency_overrides[get_current_user] = lambda: user
    return TestClient(api)


def test_a_review_date_is_kept_checked_and_reminded_at_30_days_and_on_the_day(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    api = hr_api(db, hr, org_routes.router)
    url = f"/api/org/employees/{ravi.id}/documents"
    far = {"kind": "police_verification", "number": "PV-1", "review_date": str(TODAY + timedelta(days=12 * 366))}
    assert api.post(url, json=far).status_code == 422
    r = api.post(url, json={**far, "review_date": str(TODAY + timedelta(days=30))})
    assert r.status_code == 201, r.text
    assert r.json()["review_date"] == str(TODAY + timedelta(days=30)) and r.json()["review_state"] == "due"
    d = db.get(EmployeeIdDocument, r.json()["id"])
    out = vault.run_daily(db)
    assert out["reviews"] == 1
    assert db.query(Notification).filter(Notification.employee_id == hr.id,
                                         Notification.title.like("%review the police%")).count() == 1
    assert vault.run_daily(db)["reviews"] == 0                                # once per step
    assert vault.run_daily(db, today=d.review_date)["reviews"] == 1           # and on the day
    assert vault.review_view(d, today=d.review_date + timedelta(days=1))["review_state"] == "overdue"
    assert vault.review_view(d, today=d.review_date - timedelta(days=90))["review_state"] == "ok"


def test_category_settings_restrict_and_date_new_documents(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    api = hr_api(db, hr, vault_routes.router, org_routes.router)
    got = api.get("/api/vault/category-settings").json()
    assert got["settings"]["medical"] == {"restricted": False, "review_months": 0} and "medical" in got["labels"]
    bad = api.put("/api/vault/category-settings", json={"settings": {"medical": {"review_months": 121}}})
    assert bad.status_code == 422
    assert api.put("/api/vault/category-settings", json={"settings": {"spaceship": {}}}).status_code == 422
    r = api.put("/api/vault/category-settings",
                json={"settings": {"medical": {"restricted": True}, "other": {"review_months": 12}}})
    assert r.status_code == 200 and r.json()["settings"]["medical"]["restricted"] is True
    doc = api.post(f"/api/org/employees/{ravi.id}/documents", json={"kind": "medical_fitness", "number": "MF-1"})
    assert doc.status_code == 201, doc.text
    assert db.get(EmployeeIdDocument, doc.json()["id"]).restricted is True
    pv = api.post(f"/api/org/employees/{ravi.id}/documents", json={"kind": "police_verification", "number": "PV-9"})
    assert db.get(EmployeeIdDocument, pv.json()["id"]).review_date == vault._add_months(TODAY, 12)
    given = str(TODAY + timedelta(days=40))
    pv2 = api.post(f"/api/org/employees/{ravi.id}/documents",
                   json={"kind": "police_verification", "number": "PV-10", "review_date": given})
    assert pv2.json()["review_date"] == given                                 # a date given by HR wins
    emp = make_employee(db, "Plain")
    who = {"u": emp}
    api2 = _api(db, vault_routes.router)
    api2.dependency_overrides[get_current_user] = lambda: who["u"]
    assert TestClient(api2).get("/api/vault/category-settings").status_code == 403
    assert vault._add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_acceptances_count_on_day_one_even_after_the_step_is_switched_off(db):
    hr, boss, c = joiner(db)
    conduct = policy(db, "Code of Conduct")
    joiner_policies.acknowledge(db, c, conduct.id)
    pre.save_settings(db, {"policies": False})
    emp = make_employee(db, "Ravi Kumar")
    assert joiner_policies.at_hire(db, c, emp) == 1


def test_an_edit_keeps_the_review_date_unless_sent_and_an_old_one_can_stay(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    api = hr_api(db, hr, org_routes.router)
    r = api.post(f"/api/org/employees/{ravi.id}/documents",
                 json={"kind": "police_verification", "number": "PV-1", "review_date": str(TODAY + timedelta(days=90))})
    did = r.json()["id"]
    assert api.put(f"/api/org/documents/{did}", json={"kind": "police_verification", "number": "PV-1",
                                                      "notes": "Seen"}).status_code == 200
    d = db.get(EmployeeIdDocument, did)
    assert d.review_date == TODAY + timedelta(days=90)                         # not sent: kept
    old = TODAY - timedelta(days=500)
    d.review_date = old
    db.commit()
    same = api.put(f"/api/org/documents/{did}", json={"kind": "police_verification", "number": "PV-1",
                                                      "review_date": str(old)})
    assert same.status_code == 200, same.text                                  # long overdue, left as it is
    moved = api.put(f"/api/org/documents/{did}", json={"kind": "police_verification", "number": "PV-1",
                                                       "review_date": str(old - timedelta(days=1))})
    assert moved.status_code == 422
    assert api.post(f"/api/org/employees/{ravi.id}/documents",
                    json={"kind": "other", "number": "X-1", "review_date": str(old)}).status_code == 422
