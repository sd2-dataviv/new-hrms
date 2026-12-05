"""Roadmap 34 K: the quarterly access review (start, confirm / remove through the employee edit, audit, scoping,
reminders, signed result, exports) and the evidence pack (contents, no secrets, Group HR only).

    pytest tests/test_compliance_pack.py -v
"""
import io
import json
import zipfile
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.models.access_review import AccessReview, AccessReviewItem
from app.models.audit_log import AuditLog
from app.models.integrations import ApiKey
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.security import AccountSecurity, LoginEvent
from app.models.sso import SsoProvider
from app.services import access_review as svc
from app.services import evidence_pack, inbox, secretbox
from app.services.audit_service import log_action
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
MFA_SECRET = "JBSWY3DPEHPK3PXP"
HASH = "$2b$12$abcdefghijklmnopqrstuuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0"


@pytest.fixture
def org(db, monkeypatch):
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")        # managers sign in and confirm their team
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hrtwo", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    boss2 = make_employee(db, "Bosstwo", role="manager")
    sita = make_employee(db, "Sita", manager=boss2)
    lone = make_employee(db, "Lone")
    lone.name = "लोन कुमार"                                          # a Hindi name in the PDF
    ent = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india")
    db.add(ent)
    db.commit()
    return {"hr": hr, "hr2": hr2, "boss": boss, "ravi": ravi, "boss2": boss2, "sita": sita, "lone": lone, "ent": ent}


def err(fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


def item_of(db, r, emp):
    return db.query(AccessReviewItem).filter_by(review_id=r.id, employee_id=emp.id).one()


def actions(db, action):
    return db.query(AuditLog).filter_by(action=action).all()


def test_review_flow_sign_off_and_exports(db, org):
    hr, boss, ravi, lone = org["hr"], org["boss"], org["ravi"], org["lone"]
    db.add(HRScope(employee_id=org["hr2"].id, entity_id=org["ent"].id))
    db.commit()
    assert err(svc.start, db, org["hr2"]).status_code == 403                 # HR limited to one entity
    assert err(svc.start, db, boss).status_code == 403
    r = svc.start(db, hr, due_on=date.today() + timedelta(days=10))
    assert r.status == "open" and r.name.startswith("Access review ")
    assert err(svc.start, db, hr).status_code == 409                         # one open at a time
    assert db.query(AccessReviewItem).filter_by(review_id=r.id).count() == 7
    assert (item_of(db, r, ravi).reviewer_kind, item_of(db, r, ravi).reviewer_id) == ("manager", boss.id)
    assert item_of(db, r, lone).reviewer_kind == "hr" and item_of(db, r, hr).reviewer_kind == "hr"
    assert item_of(db, r, org["hr2"]).scope == "ABC India" and item_of(db, r, hr).scope == "Group HR"
    assert db.query(Notification).filter_by(employee_id=boss.id).count() == 1     # told at the start
    assert any(i["kind"] == "access_review" for i in inbox.items_for(db, boss))
    assert any(i["kind"] == "access_review_hr" for i in inbox.items_for(db, hr))

    svc.decide(db, boss, item_of(db, r, ravi), "keep", note="Still on line 2")
    it = item_of(db, r, ravi)
    assert it.decision == "keep" and it.decided_by == boss.id and it.decided_at is not None
    assert actions(db, "access_review_kept")[0].performed_by == boss.id
    assert not any(i["kind"] == "access_review" for i in inbox.items_for(db, boss))
    make_employee(db, "Hrthree", role="admin")
    assert err(svc.decide, db, hr, item_of(db, r, hr), "keep").status_code == 403    # another HR confirms mine
    svc.decide(db, hr, item_of(db, r, lone), "keep")

    assert err(svc.close, db, hr, r).status_code == 409                      # people left
    svc.close(db, hr, r, force=True)
    assert r.status == "closed" and len(r.result_sha256) == 64 and r.signature
    assert svc.verify(r) == {"signed": True, "sha256": r.result_sha256, "intact": True}
    assert r.result["totals"]["kept"] == 2 and r.result["totals"]["not_decided"] == 5
    row = next(x for x in r.result["items"] if x["name"] == "Ravi")
    assert row["decided_by"]["name"] == "Boss" and row["note"] == "Still on line 2" and row["reviewer"] == "Boss"
    assert actions(db, "access_review_signed")[0].details["sha256"] == r.result_sha256
    assert err(svc.decide, db, boss, item_of(db, r, ravi), "keep").status_code == 409   # closed
    xlsx = svc.export_xlsx(db, r)
    assert xlsx[:2] == b"PK"
    pdf = svc.export_pdf(db, r)
    assert pdf[:5] == b"%PDF-"
    tampered = json.loads(json.dumps(r.result))
    tampered["items"][0]["decision"] = "keep"
    r.result = tampered
    assert svc.verify(r)["intact"] is False


def test_removal_runs_the_employee_edit_and_is_audited(db, org):
    hr, hr2, boss2, sita = org["hr"], org["hr2"], org["boss2"], org["sita"]
    r = svc.start(db, hr)
    it = item_of(db, r, sita)
    assert svc.items_view(db, [it], False)[0]["changes"] == ["deactivate"]
    assert err(svc.decide, db, boss2, it, "remove", "hr_auditor").status_code == 422
    svc.decide(db, boss2, it, "remove", "deactivate", note="Left the line")
    db.refresh(sita)
    assert sita.is_active is False and it.applied_at is not None
    a = actions(db, "access_review_removed")[0]
    assert a.performed_by == boss2.id and a.resource_id == str(sita.id)
    assert a.details["before"]["is_active"] is True and a.details["after"]["is_active"] is False
    assert err(svc.decide, db, boss2, it, "keep").status_code == 409         # already removed
    svc.decide(db, hr, item_of(db, r, hr2), "remove", "hr_auditor")          # HR narrows another HR account
    db.refresh(hr2)
    assert hr2.hr_role == "auditor" and hr2.role == "admin"
    assert actions(db, "hr_role_changed")[0].details == {"from": "full", "to": "auditor"}
    svc.decide(db, hr, item_of(db, r, boss2), "remove", "role_employee")
    db.refresh(boss2)
    assert boss2.role == "employee"
    assert len(actions(db, "access_review_removed")) == 3
    assert err(svc.decide, db, hr, item_of(db, r, org["lone"]), "remove", "role_manager").status_code == 422


def test_a_manager_removal_needs_the_starter_to_still_be_group_hr(db, org):
    r = svc.start(db, org["hr"])
    org["hr"].is_active = False
    db.commit()
    e = err(svc.decide, db, org["boss"], item_of(db, r, org["ravi"]), "remove", "deactivate")
    assert e.status_code == 409 and org["ravi"].is_active


def test_a_manager_sees_and_decides_only_their_team(db, org):
    boss, boss2, ravi, sita = org["boss"], org["boss2"], org["ravi"], org["sita"]
    r = svc.start(db, org["hr"])
    mine = svc.my_items(db, boss)
    assert [i["name"] for i in mine["items"]] == ["Ravi"] and mine["review"]["id"] == r.id
    assert [i["name"] for i in svc.my_items(db, ravi)["items"]] == []
    assert err(svc.decide, db, boss, item_of(db, r, sita), "remove", "deactivate").status_code == 403
    assert err(svc.decide, db, ravi, item_of(db, r, ravi), "keep").status_code == 403
    assert err(svc.decide, db, boss, item_of(db, r, org["lone"]), "keep").status_code == 403   # HR's
    assert sita.is_active and actions(db, "authorization_denied")


def test_hr_only_portal_sends_everyone_to_hr(db, org, monkeypatch):
    monkeypatch.setattr(settings, "PORTAL_MODE", "hr_only")
    r = svc.start(db, org["hr"])
    assert {i.reviewer_kind for i in db.query(AccessReviewItem).filter_by(review_id=r.id)} == {"hr"}


def test_reminders(db, org):
    r = svc.start(db, org["hr"], due_on=date.today() + timedelta(days=5))
    boss = org["boss"]
    n0 = db.query(Notification).filter_by(employee_id=boss.id).count()
    assert svc.run_daily(db, date.today() + timedelta(days=1))["reminded"] == 0      # 4 days left
    assert svc.run_daily(db, date.today() + timedelta(days=2))["reminded"] > 0       # 3 days left
    assert svc.run_daily(db, date.today() + timedelta(days=2))["reminded"] == 0      # once a day
    assert svc.run_daily(db, date.today() + timedelta(days=8))["reminded"] > 0       # 3 days late
    assert db.query(Notification).filter_by(employee_id=boss.id).count() == n0 + 2
    boss.language = "hi"
    db.commit()
    svc.run_daily(db, r.due_on)
    assert db.query(Notification).filter_by(employee_id=boss.id).order_by(Notification.id.desc()).first().title \
        == svc.NOTE["hi"][0]


def _secrets(db, org):
    hr = org["hr"]
    hr.hashed_password = HASH
    db.add(AccountSecurity(employee_id=hr.id, mfa_secret=secretbox.seal(MFA_SECRET), mfa_enabled_at=svc._now(),
                           failed_count=0))
    db.add(LoginEvent(employee_id=hr.id, login_id=hr.email, ok=True, method="mfa", at=svc._now()))
    db.add(SsoProvider(name="Entra", kind="entra", issuer="https://login.example/x", client_id="cid",
                       client_secret_enc=secretbox.seal("sso-client-secret-1")))
    db.add(ApiKey(name="ERP", prefix="hrk_ab12", key_hash="f" * 64, scopes=["read"]))
    db.commit()
    log_action(db, "settings_changed", hr.id, {"password": "hunter2-secret", "api_key": "sk-live-xyz",
                                               "files_key": "abc", "sealed": secretbox.seal("x"), "ok": "kept"})
    log_action(db, "login_failed", None, {"email": "x@y.z"}, status="failure")


def test_evidence_pack_contents_and_no_secrets(db, org, monkeypatch):
    monkeypatch.setattr(settings, "SECRET_KEY", "unit-test-only-key-for-the-evidence-pack-0123")
    monkeypatch.setattr(settings, "FILES_KEY", "")
    hr = org["hr"]
    _secrets(db, org)
    r = svc.start(db, hr)
    svc.decide(db, org["boss"], item_of(db, r, org["ravi"]), "keep")
    svc.close(db, hr, r, force=True)
    f, size, names = evidence_pack.build(db, hr, date.today() - timedelta(days=7), date.today())
    z = zipfile.ZipFile(io.BytesIO(f.read()))
    files = {n.split("/", 1)[1]: z.read(n) for n in z.namelist()}
    for want in ("README.txt", "people_and_roles.csv", "two_step.csv", "admin_accounts.csv", "access_reviews.csv",
                 f"access_review_{r.id}.json", "audit_log.csv", "security_events.csv", "sign_ins.csv", "backups.json",
                 "encryption.json", "password_session_policy.json", "retention.json", "retention_runs.csv",
                 "api_keys.csv", "sso_providers.csv", "incidents.csv", "manifest.json"):
        assert want in files, want
    text = b"\n".join(files.values()).decode("utf-8")
    for secret in (HASH, MFA_SECRET, "hunter2-secret", "sk-live-xyz", "f" * 64, "sso-client-secret-1",
                   settings.SECRET_KEY, "gAAAAA", "hashed_password", "mfa_secret", "client_secret"):
        assert secret not in text, secret
    two = files["two_step.csv"].decode("utf-8-sig").splitlines()
    assert any(line.startswith(f"{hr.id},Hr,") and ",app," in line for line in two)
    adm = files["admin_accounts.csv"].decode("utf-8-sig")
    assert "Hr,hr@example.test,Full HR,Group HR,yes,app," in adm
    assert "Ravi" in files["access_reviews.csv"].decode("utf-8-sig") and "keep" in files["access_reviews.csv"].decode()
    signed = json.loads(files[f"access_review_{r.id}.json"])
    assert signed["intact"] is True and signed["sha256"] == r.result_sha256
    audit = files["audit_log.csv"].decode("utf-8-sig")
    assert "settings_changed" in audit and '"ok": "kept"' in audit.replace('""', '"')
    assert "login_failed" in files["security_events.csv"].decode() and "settings_changed" not in \
        files["security_events.csv"].decode()
    enc = json.loads(files["encryption.json"])
    assert set(enc) >= {"stored_files", "secret_key_strong", "backups"} and enc["backups"]["status"] == "not_set_up"
    pol = json.loads(files["password_session_policy.json"])
    assert pol["password"]["min_length"] == 10 and pol["sessions"]["access_token_minutes"] > 0
    man = json.loads(files["manifest.json"])
    import hashlib
    assert all(hashlib.sha256(files[n]).hexdigest() == h for n, h in man["files"].items())
    assert evidence_pack.scrub({"a": {"client_secret": "x"}, "b": ["$2b$12$zz"]}) == {"a": {"client_secret": "***"},
                                                                                     "b": ["***"]}


def test_routes_and_group_hr_only(db, org):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import access_reviews as mod
    hr, hr2, boss, ravi = org["hr"], org["hr2"], org["boss"], org["ravi"]
    who = {"u": hr}
    api = FastAPI()
    api.include_router(mod.router, prefix="/api")
    api.include_router(mod.evidence, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    res = c.post("/api/access-reviews", json={"due_on": (date.today() + timedelta(days=7)).isoformat()})
    assert res.status_code == 201, res.text
    rid = res.json()["id"]
    assert c.get("/api/access-reviews").json()["reviews"][0]["counts"]["total"] == 7
    z = c.get("/api/evidence-pack", params={"start": (date.today() - timedelta(days=3)).isoformat()})
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert "evidence/manifest.json" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert actions(db, "evidence_pack_downloaded")[0].performed_by == hr.id
    assert c.get("/api/evidence-pack", params={"start": "2020-01-01"}).status_code == 422      # over 400 days
    assert c.get(f"/api/access-reviews/{rid}/export.xlsx").status_code == 200

    who["u"] = boss
    mine = c.get("/api/access-reviews/mine").json()
    assert [i["name"] for i in mine["items"]] == ["Ravi"]
    assert c.post(f"/api/access-reviews/items/{mine['items'][0]['id']}/decide",
                  json={"decision": "keep"}).json()["decision"] == "keep"
    assert c.get("/api/evidence-pack").status_code == 403
    assert c.get(f"/api/access-reviews/{rid}").status_code == 403
    assert c.post(f"/api/access-reviews/{rid}/close", json={"force": True}).status_code == 403
    who["u"] = ravi
    assert c.get("/api/evidence-pack").status_code == 403
    db.add(HRScope(employee_id=hr2.id, entity_id=org["ent"].id))
    db.commit()
    who["u"] = hr2
    assert c.get("/api/evidence-pack").status_code == 403                    # HR limited to one entity
    assert c.get("/api/access-reviews").status_code == 403
    who["u"] = hr
    d = c.get(f"/api/access-reviews/{rid}", params={"who": "manager"}).json()
    assert {i["name"] for i in d["items"]} == {"Ravi", "Sita"}
    assert c.post(f"/api/access-reviews/{rid}/close", json={"force": True}).json()["verify"]["intact"] is True
    assert c.get(f"/api/access-reviews/{rid}/export.pdf").content[:5] == b"%PDF-"
