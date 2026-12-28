"""§77 (§66 phase 11): hiring leftovers: JD template versions, the JD document and managers' proposals; employees
applying for internal jobs (ADR 0016); a failed knock-out goes to HR review by default (ADR 0015).

    pytest tests/test_sop_leftovers_p11_hiring.py -v
"""
import pytest
from fastapi.testclient import TestClient

from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.models.audit_log import AuditLog
from app.models.notification import Notification
from app.models.recruit import Applicant, Application, JobTemplate
from app.routers import recruit as recruit_routes
from app.routers import recruit_channels as channel_routes
from app.services import exits, inbox, internal_applications, vault
from app.services import recruit_core as rc
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_recruit_p4_manager import quiet, world  # noqa: F401  (quiet: autouse fixture)

pytestmark = pytest.mark.unit
PDF = b"%PDF-1.4 job description"
BASE = {"name": "CNC Operator", "designation": "CNC Operator", "description": "Runs CNC machines."}


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))


def as_user(db, who, *routers):
    api = _api(db, *(routers or (recruit_routes.router,)))
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def told(db, emp) -> list[str]:
    return [n.title for n in db.query(Notification).filter(Notification.employee_id == emp.id)]


# ─────────────────────────────────────────────────────────────── R1 versions and the JD document

def test_every_change_is_a_version_and_an_old_one_can_be_restored(db):
    w = world(db)
    who = {"u": w.hr}
    api = as_user(db, who)
    r = api.post("/api/recruit/templates", json=BASE)
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert r.json()["version"] == 1
    r = api.put(f"/api/recruit/templates/{tid}", json={"description": "Runs CNC and VMC machines.",
                                                       "version_note": "VMC added"})
    assert r.json()["version"] == 2
    same = api.put(f"/api/recruit/templates/{tid}", json={"description": "Runs CNC and VMC machines."})
    assert same.json()["version"] == 2                                       # nothing changed: no new version
    vs = api.get(f"/api/recruit/templates/{tid}/versions").json()
    assert [v["version"] for v in vs] == [2, 1] and vs[0]["note"] == "VMC added" and vs[0]["changed_by"] == w.hr.name
    r = api.post(f"/api/recruit/templates/{tid}/restore", json={"version": 1})
    assert r.status_code == 200 and r.json()["version"] == 3 and r.json()["description"] == "Runs CNC machines."
    assert api.post(f"/api/recruit/templates/{tid}/restore", json={"version": 3}).json()["code"] == "version_in_use"
    assert api.post(f"/api/recruit/templates/{tid}/restore", json={"version": 9}).status_code == 404
    who["u"] = w.boss
    assert api.post(f"/api/recruit/templates/{tid}/restore", json={"version": 1}).status_code == 403
    assert len(api.get(f"/api/recruit/templates/{tid}/versions").json()) == 3       # managers read them


def test_a_template_from_before_keeps_its_old_text_as_its_first_version(db):
    w = world(db)
    t = JobTemplate(name="Welder", designation="Welder", description="Old text", questions=[], skills=[], rounds=[])
    db.add(t)
    db.commit()
    api = as_user(db, {"u": w.hr})
    assert api.put(f"/api/recruit/templates/{t.id}", json={"description": "New text"}).json()["version"] == 2
    vs = api.get(f"/api/recruit/templates/{t.id}/versions").json()
    assert vs[1]["fields"]["description"] == "Old text" and vs[1]["note"].startswith("As it was")


def test_the_jd_document_is_a_pdf_kept_with_its_version(db):
    w = world(db)
    who = {"u": w.hr}
    api = as_user(db, who)
    tid = api.post("/api/recruit/templates", json=BASE).json()["id"]
    url = f"/api/recruit/templates/{tid}/file"
    assert api.post(url, files={"file": ("jd.jpg", b"\xff\xd8\xff\xe0" + b"1" * 100, "image/jpeg")}).status_code == 415
    r = api.post(url, files={"file": ("jd.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["file"] == {"name": "jd.pdf", "size": len(PDF)} and r.json()["version"] == 2
    assert api.get(url).content == PDF
    r = api.delete(url)
    assert r.json()["file"] is None and r.json()["version"] == 3
    assert api.get(url).status_code == 404 and api.delete(url).status_code == 404
    assert api.get(f"{url}?version=2").content == PDF                       # the old version still has it
    who["u"] = w.boss
    assert api.get(f"{url}?version=2").status_code == 200
    assert api.post(url, files={"file": ("jd.pdf", PDF, "application/pdf")}).status_code == 403


# ─────────────────────────────────────────────────────────────── R1 managers' proposals

def test_a_manager_proposes_and_hr_approves(db):
    w = world(db)
    who = {"u": w.hr}
    api = as_user(db, who)
    tid = api.post("/api/recruit/templates", json=BASE).json()["id"]
    url = f"/api/recruit/templates/{tid}/proposals"
    who["u"] = w.boss
    assert api.post(url, json={"changes": {"name": "Something else"}}).status_code == 422     # HR's part
    assert api.post(url, json={"changes": {"description": "Runs CNC machines."}}).json()["code"] == "no_change"
    r = api.post(url, json={"changes": {"description": "Runs CNC machines on two shifts.", "experience_min": 2},
                            "note": "We run two shifts now"})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["changes"] == {"description": "Runs CNC machines on two shifts.", "experience_min": 2}
    assert "JD template change proposed: CNC Operator" in told(db, w.hr)
    assert [p["id"] for p in api.get("/api/recruit/template-proposals").json()] == [pid]
    who["u"] = w.other                                                       # another manager
    assert api.get("/api/recruit/template-proposals").json() == []
    assert api.post(f"/api/recruit/template-proposals/{pid}/withdraw").status_code == 404
    assert api.post(f"/api/recruit/template-proposals/{pid}/approve", json={}).status_code == 403
    items = [i for i in inbox.items_for(db, w.hr) if i["kind"] == "jd_proposal"]
    assert [i["id"] for i in items] == [pid] and items[0]["link"] == f"/hiring/templates?proposal={pid}"
    assert not [i for i in inbox.items_for(db, w.boss) if i["kind"] == "jd_proposal"]
    who["u"] = w.hr
    assert api.post(f"/api/recruit/template-proposals/{pid}/return", json={}).status_code == 422   # say why
    r = api.post(f"/api/recruit/template-proposals/{pid}/approve", json={"note": "Thanks"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["version_made"] == 2
    t = db.get(JobTemplate, tid)
    assert t.description == "Runs CNC machines on two shifts." and t.experience_min == 2
    assert api.post(f"/api/recruit/template-proposals/{pid}/approve", json={}).json()["code"] == "proposal_closed"
    assert "JD template CNC Operator: your change was approved" in told(db, w.boss)
    assert not [i for i in inbox.items_for(db, w.hr) if i["kind"] == "jd_proposal"]
    assert db.query(AuditLog).filter(AuditLog.action == "job_template_proposal_approved").count() == 1


def test_a_proposal_hr_overtook_goes_back_and_nobody_decides_their_own(db):
    w = world(db)
    who = {"u": w.hr}
    api = as_user(db, who)
    tid = api.post("/api/recruit/templates", json=BASE).json()["id"]
    url = f"/api/recruit/templates/{tid}/proposals"
    who["u"] = w.boss
    pid = api.post(url, json={"changes": {"description": "Two shifts."}}).json()["id"]
    later = api.post(url, json={"changes": {"education": "ITI"}}).json()["id"]
    assert api.post(f"/api/recruit/template-proposals/{later}/withdraw").json()["status"] == "withdrawn"
    who["u"] = w.hr
    api.put(f"/api/recruit/templates/{tid}", json={"description": "Three shifts."})
    r = api.post(f"/api/recruit/template-proposals/{pid}/approve", json={})
    assert r.status_code == 409 and r.json()["code"] == "template_changed"
    r = api.post(f"/api/recruit/template-proposals/{pid}/return", json={"note": "Propose again on the new text"})
    assert r.json()["status"] == "returned" and "returned" in told(db, w.boss)[-1]
    own = api.post(url, json={"changes": {"education": "Diploma"}}).json()["id"]
    assert api.post(f"/api/recruit/template-proposals/{own}/approve", json={}).json()["code"] == "own_proposal"
    assert not [i for i in inbox.items_for(db, w.hr) if i["kind"] == "jd_proposal"]   # not their own
    who["u"] = w.hr2
    assert api.post(f"/api/recruit/template-proposals/{own}/approve", json={}).status_code == 200


# ─────────────────────────────────────────────────────────────── R2 internal applications

def test_an_employee_applies_once_hr_sees_it_is_internal_and_it_can_be_withdrawn(db):
    w = world(db)
    w.v.status = "open"
    asha = make_employee(db, "Asha", manager=w.other)
    asha.designation = "Machinist"
    db.commit()
    who = {"u": asha}
    api = as_user(db, who, channel_routes.router, recruit_routes.router)
    url = f"/api/recruit/channels/internal-jobs/{w.v.id}/apply"
    r = api.post(url, data={"note": "I run the VMC on nights"},
                 files={"resume": ("cv.pdf", b"%PDF-1.4 my resume", "application/pdf")})
    assert r.status_code == 201, r.text
    assert r.json()["title"] == "CNC Operator" and r.json()["closed"] is False
    a = db.query(Applicant).filter(Applicant.internal_employee_id == asha.id).one()
    app = db.query(Application).filter(Application.applicant_id == a.id).one()
    assert a.source == "internal" and len(a.files) == 1 and app.source == "internal"
    assert api.post(url, data={}).json()["code"] == "already_applied"
    assert "Internal application: CNC Operator" in told(db, w.hr)            # the recruiter
    assert told(db, w.other) == []                                           # the manager: only if HR says so
    assert [m["id"] for m in api.get("/api/recruit/channels/internal-applications/mine").json()] == [app.id]
    who["u"] = w.hr
    seen = api.get(f"/api/recruit/applicants/{a.id}").json()
    assert seen["internal"]["name"] == "Asha" and seen["internal"]["manager"] == w.other.name
    who["u"] = make_employee(db, "Nosy")
    assert api.post(f"/api/recruit/channels/internal-applications/{app.id}/withdraw").status_code == 404
    who["u"] = asha
    r = api.post(f"/api/recruit/channels/internal-applications/{app.id}/withdraw")
    assert r.status_code == 200 and r.json()["closed"] is True
    again = api.post(f"/api/recruit/channels/internal-applications/{app.id}/withdraw")
    assert again.json()["code"] == "application_closed"


def test_someone_leaving_cannot_apply_and_the_manager_hears_only_when_hr_says_so(db):
    w = world(db)
    w.v.status = "open"
    asha = make_employee(db, "Asha", manager=w.other)
    ravi = make_employee(db, "Ravi", manager=w.other)
    db.commit()
    exits.resign(db, asha, None, "Moving away", None)
    with pytest.raises(AppError) as e:
        internal_applications.apply(db, asha, w.v.id)
    assert e.value.code == "on_notice"
    rc.save_settings(db, {"internal_tell_manager": True})
    db.commit()
    internal_applications.apply(db, ravi, w.v.id)
    assert "Ravi applied for an internal job" in told(db, w.other)
    w.v.status = "closed"
    db.commit()
    with pytest.raises(Exception) as e:
        internal_applications.apply(db, make_employee(db, "Late"), w.v.id)
    assert getattr(e.value, "status_code", None) == 422


# ─────────────────────────────────────────────────────────────── R3 knock-out answers

def test_a_failed_knockout_goes_to_hr_review_unless_hr_chose_otherwise(db):
    assert rc.DEFAULTS["meera_knockout"] is False and rc.settings_of(db)["meera_knockout"] is False
    rc.save_settings(db, {"meera_knockout": True})
    assert rc.settings_of(db)["meera_knockout"] is True
