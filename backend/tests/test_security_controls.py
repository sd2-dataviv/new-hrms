"""Roadmap 35 B: security checks, the tamper-evident audit digests and snapshots, registers, policy re-sign,
the starter pack."""
import json
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.models.audit_log import AuditLog
from app.models.hr_policy import HRPolicy, PolicyAck
from app.models.learning import Course, CourseRule
from app.models.security_controls import AuditDigest, ControlSnapshot, SecAction, SecRisk
from app.services import controls, sec_registers as reg, security_pack, vault

from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture
def hr(db):
    return make_employee(db, "Hr", role="admin")


def _log(db, when: datetime, action="x"):
    db.add(AuditLog(action=action, timestamp=when, details={}))
    db.commit()


def test_every_check_runs_and_gives_a_known_status(db, hr):
    results = controls.run_checks(db)
    assert len(results) == len(controls.CHECKS)
    assert {r["status"] for r in results} <= set(controls.STATUSES)
    assert all(r["title"] and r["area"] in controls.AREAS for r in results)
    assert not [r for r in results if r["value"] == "Could not check"], [r["key"] for r in results
                                                                          if r["value"] == "Could not check"]


def test_only_hr_sees_the_page(db, hr):
    worker = make_employee(db, "Worker")
    with pytest.raises(HTTPException):
        controls.view(db, worker)
    v = controls.view(db, hr)
    assert v["can_edit"] and v["counts"]


def test_audit_digest_catches_a_changed_row(db, hr):
    today = date.today()
    for d in (3, 2, 1):
        _log(db, datetime.combine(today - timedelta(days=d), datetime.min.time()) + timedelta(hours=10))
    assert controls.digest_days(db, today) >= 3
    assert controls.digest_days(db, today) == 0                        # idempotent
    assert controls.verify_audit(db)["intact"]
    row = db.query(AuditLog).order_by(AuditLog.id).offset(1).first()
    row.action = "changed"
    db.commit()
    v = controls.verify_audit(db)
    assert not v["intact"] and v["broken_day"] == (today - timedelta(days=2)).isoformat()


def test_audit_digest_catches_a_deleted_row(db, hr):
    today = date.today()
    _log(db, datetime.combine(today - timedelta(days=1), datetime.min.time()) + timedelta(hours=9))
    _log(db, datetime.combine(today - timedelta(days=1), datetime.min.time()) + timedelta(hours=11))
    controls.digest_days(db, today)
    db.delete(db.query(AuditLog).order_by(AuditLog.id.desc()).first())
    db.commit()
    assert not controls.verify_audit(db)["intact"]


def test_snapshots_are_chained(db, hr):
    today = date.today()
    for d in (2, 1, 0):
        controls.snapshot(db, today - timedelta(days=d))
    controls.snapshot(db, today)                                        # same day again: no second row
    assert db.query(ControlSnapshot).count() == 3
    assert controls.verify_snapshots(db)["intact"]
    s = db.query(ControlSnapshot).order_by(ControlSnapshot.day).offset(1).first()
    s.passed += 1
    db.commit()
    assert not controls.verify_snapshots(db)["intact"]


def test_nightly_alerts_when_the_record_was_changed(db, hr, monkeypatch):
    sent = []
    from app.services import monitoring
    monkeypatch.setattr(monitoring, "alert", lambda db, title, msg: sent.append(title))
    _log(db, datetime.utcnow() - timedelta(days=1))
    out = controls.nightly(db)
    assert out["audit_intact"] and not sent
    db.query(AuditDigest).first().digest = "f" * 64
    db.commit()
    controls.nightly(db)
    assert sent == ["Security record changed"]


def test_attest_needs_a_note_and_expires(db, hr):
    with pytest.raises(HTTPException):
        controls.attest(db, hr, "offsite_backup", "ok")
    a = controls.attest(db, hr, "offsite_backup", "Copied to the Mumbai NAS, restore tested")
    assert a.valid_until == date.today() + timedelta(days=92)
    r = {x["key"]: x for x in controls.run_checks(db)}
    assert r["offsite_backup"]["status"] == "pass"


def test_a_high_risk_not_accepted_fails(db, hr):
    reg.save(db, hr, "risks", {"title": "Laptop theft", "likelihood": 4, "impact": 5})
    assert {x["key"]: x for x in controls.run_checks(db)}["risks"]["status"] == "fail"
    r = db.query(SecRisk).one()
    reg.save(db, hr, "risks", {"residual_likelihood": 2, "residual_impact": 3}, r)
    assert {x["key"]: x for x in controls.run_checks(db)}["risks"]["status"] != "fail"


def test_registers_check_input_and_rights(db, hr):
    worker = make_employee(db, "Worker")
    with pytest.raises(HTTPException):
        reg.save(db, worker, "vendors", {"name": "AWS", "service": "Hosting"})
    with pytest.raises(HTTPException):
        reg.save(db, hr, "risks", {"title": "X", "likelihood": 9})
    v = reg.save(db, hr, "vendors", {"name": "AWS", "service": "Hosting", "data_shared": "All HR data"})
    row = reg.listing(db, hr, "vendors")[0]
    assert row["no_dpa"] and v.review_due
    a = reg.save(db, hr, "actions", {"title": "Turn on MFA for the root account", "source": "audit"})
    with pytest.raises(HTTPException):
        reg.save(db, hr, "actions", {"status": "done"}, a)               # no evidence yet
    reg.save(db, hr, "actions", {"status": "done", "evidence": "Done on 5 Dec, screenshot in the vault"}, a)
    a = db.get(SecAction, a.id)
    assert a.closed_by == hr.id and a.closed_at
    with pytest.raises(HTTPException):
        reg.save(db, hr, "reviews", {"kind": "pen_test", "held_on": (date.today() + timedelta(days=3)).isoformat()})


def test_risk_import_adds_then_updates(db, hr):
    csv = (b"id,risk,asset,likelihood_1_5,impact_1_5,controls_in_the_hrms,company_actions,treatment,"
           b"residual_likelihood,residual_impact,owner,soa_ids\n"
           b"R1,Stolen password,Accounts,4,4,Two-step,Training,reduce,2,3,IT,A.5.17\n"
           b"R2,,x,1,1,,,reduce,,,,\n")
    out = reg.import_risks(db, hr, csv)
    assert out["added"] == 1 and not out["errors"]
    out = reg.import_risks(db, hr, csv.replace(b"4,4", b"5,5"))
    assert out["changed"] == 1 and db.query(SecRisk).one().impact == 5


def test_security_policy_must_be_signed_again_after_a_year(db, hr):
    p = HRPolicy(policy_name="Acceptable use", category="security", description="Text", is_active=True,
                 resign_months=12)
    db.add(p)
    db.commit()
    vault.publish(db, hr, p, True, {"access_only": True})
    worker = make_employee(db, "Worker")
    assert p not in vault.pending_for(db, worker)                      # HR access only
    assert p in vault.pending_for(db, hr)
    vault.acknowledge(db, hr, p, None, None)
    assert p not in vault.pending_for(db, hr)
    ack = db.query(PolicyAck).one()
    ack.acknowledged_at = datetime.utcnow() - timedelta(days=400)
    db.commit()
    assert p in vault.pending_for(db, hr)                              # a year on: sign again
    vault.acknowledge(db, hr, p, None, None)
    assert db.query(PolicyAck).count() == 1 and p not in vault.pending_for(db, hr)


def test_starter_pack_adds_once(db, hr):
    out = security_pack.install(db, hr)
    assert out["policies"] == 12 and out["course"] and out["rule"] and out["risks"] > 5
    c = db.query(Course).filter_by(category="security").one()
    assert c.pass_mark == 80 and c.validity_months == 12 and len(c.items) == 16
    assert db.query(CourseRule).one().who == "hr_access"
    again = security_pack.install(db, hr)
    assert again == {"policies": 0, "course": False, "rule": False, "risks": 0}
    assert db.query(HRPolicy).filter_by(category="security").count() == 12


def test_evidence_pack_has_the_controls_record(db, hr):
    import zipfile
    from app.services import evidence_pack
    controls.snapshot(db)
    reg.save(db, hr, "vendors", {"name": "AWS", "service": "Hosting"})
    f, size, parts = evidence_pack.build(db, hr, date.today() - timedelta(days=7), date.today())
    assert {"controls_daily.csv", "audit_digests.csv", "controls_now.json", "register_vendors.csv"} <= set(parts)
    assert "security_controls_error.txt" not in parts
    z = zipfile.ZipFile(f)
    assert b"AWS" in z.read("evidence/register_vendors.csv")


def test_catch_up_runs_once_a_day(db, hr, monkeypatch):
    from app.services import vault as v
    calls = []
    monkeypatch.setattr(v, "resign_due", lambda db: calls.append(1) or 0)
    assert not controls.done_today(db)
    controls.nightly(db)
    assert controls.done_today(db) and calls == [1]


def test_the_page_reads_the_last_audit_check_not_every_row(db, hr, monkeypatch):
    """37 B9: a view hashed every sealed audit row (twice); now it reads the last Verify / nightly result."""
    today = date.today()
    _log(db, datetime.combine(today - timedelta(days=1), datetime.min.time()) + timedelta(hours=10))
    controls.digest_days(db, today)
    runs = []
    real = controls._verify_audit
    monkeypatch.setattr(controls, "_verify_audit", lambda db_: runs.append(1) or real(db_))
    controls.view(db, hr)
    controls.view(db, hr)
    assert len(runs) == 1                                               # once, then the kept result
    db.query(AuditLog).first().action = "changed"
    db.commit()
    assert controls.view(db, hr)["audit_chain"]["intact"]               # not rehashed on a view
    assert not controls.verify_audit(db)["intact"]                      # Verify (and nightly) check in full
    v = controls.view(db, hr)
    assert not v["audit_chain"]["intact"] and len(runs) == 2
    assert next(r for r in v["checks"] if r["key"] == "audit_chain")["status"] == "fail"
    _log(db, datetime.combine(today, datetime.min.time()) + timedelta(hours=1))
    controls.digest_days(db, today + timedelta(days=1))                 # a new sealed day: the next view checks again
    controls.view(db, hr)
    assert len(runs) == 3
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, controls.AUDIT_CHECK_KEY)
    row.value = json.dumps({**json.loads(row.value), "checked_at": "2000-01-01T00:00:00Z"})
    db.commit()
    controls.view(db, hr)                                               # too old: checked again
    assert len(runs) == 4
