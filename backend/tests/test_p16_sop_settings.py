"""§82 (Phase 16): the client's SOP settings made in one step: a dry run saves nothing, apply sets every area and
audits it, a second run changes nothing, and what HR built is kept.

    pytest tests/test_p16_sop_settings.py -v
"""
import pytest
from sqlalchemy.orm import sessionmaker

from app.models.audit_log import AuditLog
from app.models.disclosure import DisclosureForm
from app.models.journey import JourneyStep, JourneyTemplate
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.probation import ProbationPolicy
from app.services import exit_details, exits, journeys, probation
from app.services import recruit_core as rc
from app.services import sop_settings as sop
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture
def jm(db):
    ent = LegalEntity(name="Caribbean Co", country="JM", currency="JMD", timezone="America/Jamaica",
                      payroll_pack="jamaica", is_default=True, weekend_days=[5, 6], registration={}, rules={})
    db.add(ent)
    db.flush()
    db.query(Location).update({Location.entity_id: ent.id})
    db.commit()
    return ent


@pytest.fixture
def hr(db):
    return make_employee(db, "Hrhead", role="admin")


def audits(db):
    return db.query(AuditLog).filter(AuditLog.action == "sop_settings_applied").all()


def test_a_dry_run_lists_every_area_and_saves_nothing(db, jm, hr):
    before = rc.settings_of(db)
    out = sop.run(db, jm)
    db.rollback()
    assert {c["area"] for c in out["changes"]} == {"Hiring", "Probation", "Onboarding", "Exits", "Disclosures"}
    assert not out["applied"] and "dry run" in sop.report(out)
    assert rc.settings_of(db) == before
    assert db.query(ProbationPolicy).count() == 0 and db.query(DisclosureForm).count() == 0
    assert db.query(JourneyTemplate).filter(JourneyTemplate.name == sop.ONBOARDING_NAME).count() == 0
    assert exits.settings_of(db)["interview_form"] is None and not audits(db)


def test_apply_sets_the_sops_values_and_audits_each_area(db, jm, hr):
    out = sop.run(db, jm, hr)
    assert out["applied"] and out["changes"]
    s = rc.settings_of(db)
    assert (s["advert_approval"], s["booking_notice_hours"], s["hire_question"], s["offer_reply_days"]) == (
        True, 48, "yes_no", 3)
    assert [(c["name"], c["kind"], c["run_days"]) for c in s["posting_channels"]] == [
        ("Sunday Gleaner", "newspaper", 7), ("caribbeanjobs.com", "job_board", 7)]
    p = db.query(ProbationPolicy).filter(ProbationPolicy.entity_id == jm.id).one()
    assert (p.length_days, p.checkin_days, p.early_reminder_days, p.max_extension_days, p.notice_days) == (
        90, [30, 60], 14, 90, 14)
    t = db.query(JourneyTemplate).filter(JourneyTemplate.name == sop.ONBOARDING_NAME).one()
    titles = [s.title for s in sorted(t.steps, key=lambda s: s.sort)]
    assert t.conditions == {"entity_id": jm.id} and "ID card from The ID Man" in titles
    assert len(titles) == len(sop.ONBOARDING_STEPS)
    x = exits.settings_of(db)
    assert x["retirement_ages_by_gender"][str(jm.id)] == {"male": 65, "female": 60}
    assert x["interview_form"] == exit_details.clean_form(exit_details.SOP_INTERVIEW_FORM)
    forms = {f.title: f for f in db.query(DisclosureForm).filter(DisclosureForm.entity_id == jm.id)}
    related, connected = (forms["Related-Party Transactions Disclosure"],
                          forms["Stock Exchange Connected Party Disclosure"])
    assert related.is_active and not connected.is_active
    assert (related.on_joining, related.yearly, related.yearly_month) == (True, "first_business_day", 1)
    assert {a.details["area"] for a in audits(db)} == {"Hiring", "Probation", "Onboarding", "Exits", "Disclosures"}
    assert {a.performed_by for a in audits(db)} == {hr.id}


def test_a_second_run_changes_nothing(db, jm, hr):
    sop.run(db, jm, hr)
    n = len(audits(db))
    again = sop.run(db, jm, hr)
    assert again["changes"] == [] and "Nothing to change" in sop.report(again)
    assert len(audits(db)) == n and db.query(DisclosureForm).count() == 2


def test_what_hr_built_is_kept(db, jm, hr):
    rc.save_settings(db, {"posting_channels": [{"name": "The Observer", "kind": "newspaper", "run_days": 14}]})
    exits.save_settings(db, {"interview_form": {"name": "Ours", "sections": [
        {"key": "why", "title": "Why Are You Leaving", "kind": "choices", "options": ["Pay", "Other"]}]}})
    db.add(ProbationPolicy(entity_id=jm.id, length_days=180, checkin_days=[30, 60, 90], max_extension_days=0,
                           notice_days=7, decision_lead_days=10, is_active=True))
    t = JourneyTemplate(kind="onboarding", name=sop.ONBOARDING_NAME, conditions={"entity_id": jm.id})
    t.steps = [JourneyStep(sort=10, title="Background check", owner="security", offset_days=-20)]
    db.add(t)
    db.commit()
    out = sop.run(db, jm, hr)
    assert [c["name"] for c in rc.settings_of(db)["posting_channels"]] == [
        "The Observer", "Sunday Gleaner", "caribbeanjobs.com"]
    assert exits.settings_of(db)["interview_form"]["name"] == "Ours"
    assert "Kept HR's own exit interview form." in out["notes"]
    p = db.query(ProbationPolicy).filter(ProbationPolicy.entity_id == jm.id).one()
    assert (p.length_days, p.checkin_days, p.early_reminder_days, p.notice_days, p.decision_lead_days) == (
        90, [30, 60], 14, 7, 10)
    db.refresh(t)
    mine = [s for s in t.steps if s.title == "Background check"]
    assert len(mine) == 1 and mine[0].owner == "security" and len(t.steps) == len(sop.ONBOARDING_STEPS)


def test_a_jamaican_joiner_gets_the_sop_template_and_90_days(db, jm, hr):
    sop.run(db, jm, hr)
    emp = make_employee(db, "Joiner")
    assert journeys.pick_template(db, "onboarding", emp).name == sop.ONBOARDING_NAME
    db.query(ProbationPolicy).delete()
    db.commit()
    assert probation.policy_for(db, emp).length_days == 90          # the country default, nothing saved


def test_the_company_and_the_person_are_checked(db, jm, hr):
    assert sop.pick_entity(db, None).id == jm.id
    assert sop.pick_entity(db, "caribbean co").id == jm.id and sop.pick_entity(db, str(jm.id)).id == jm.id
    with pytest.raises(ValueError, match="No active company"):
        sop.pick_entity(db, "Nowhere")
    db.add(LegalEntity(name="Second JM", country="JM", currency="JMD", timezone="America/Jamaica",
                       payroll_pack="jamaica", weekend_days=[5, 6], registration={}, rules={}))
    db.commit()
    with pytest.raises(ValueError, match="Give --entity"):
        sop.pick_entity(db, None)
    assert sop.check_by(db, "HRHEAD@example.test").id == hr.id
    clerk = make_employee(db, "Clerk")
    for email in (None, clerk.email, "nobody@example.test"):
        with pytest.raises(ValueError):
            sop.check_by(db, email)


def test_the_command_runs_dry_and_refuses_apply_without_a_person(db, jm, hr, monkeypatch, capsys):
    import app.core.database as database
    from scripts import sop_settings as cli
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=db.get_bind()))
    assert cli.main([]) == 0
    assert "Would change" in capsys.readouterr().out and db.query(ProbationPolicy).count() == 0
    assert cli.main(["--apply"]) == 2
    assert "Give --by" in capsys.readouterr().err
    assert cli.main(["--apply", "--by", hr.email]) == 0
    assert "Applied" in capsys.readouterr().out
    assert cli.main([]) == 0 and "Nothing to change" in capsys.readouterr().out
