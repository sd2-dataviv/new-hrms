"""§80 (phase 14): the offboarding details of the SOPs: the pension administrator's notice, a configurable exit
interview, the signed separation checklist and the SOP's items, home security, the redundancy meetings and
counselling, abandonment confirmations, final documents by e-mail, a death's notice by e-mail and the F&F by the
nominees' shares, the fixed asset notice (criteria 11-17 of docs/requirements/sop-details-after-p12.md).

    pytest tests/test_p14_offboarding.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from starlette.exceptions import HTTPException

from app.core.errors import AppError
from app.models.asset import AssetCategory
from app.models.candidate import Candidate
from app.models.compliance import FinalSettlement
from app.models.document import Document
from app.models.esign import SignRequest
from app.models.exit import ExitAlert, ExitCase
from app.models.feed import FeedPost
from app.models.notification import Notification
from app.models.preboarding import Preboarding
from app.routers import compliance as compliance_routes
from app.routers import documents
from app.routers import esign as esign_routes
from app.routers import exits as exit_routes
from app.services import assets, case_access, esign, exit_details, exit_extras, exit_playbooks, exits, feed, journeys
from app.services import vault
from signing import SIG
from test_offboarding_69 import client, owners, quiet, team, told  # noqa: F401  (quiet: autouse fixture)
from test_punches import db, make_employee, office  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))
    monkeypatch.setattr(esign, "DIR", str(tmp_path / "esign"))
    monkeypatch.setattr(esign.settings, "COMPANY_ADDRESS", "1 Test Road")


def tasks(case) -> dict:
    return {t.title: t for t in case.journey.tasks}


def laptop(db, hr, serial="SN-77"):
    assets.ensure_defaults(db)
    cat = db.query(AssetCategory).filter(AssetCategory.name == "Laptop").one()
    return assets.create(db, hr, {"category_id": cat.id, "name": "Dell Latitude", "serial": serial, "cost": 72_000,
                                  "purchase_date": "2025-06-15"})


def returned_laptop(db, t, case):
    a = laptop(db, t.hr)
    assets.assign(db, t.hr, a, t.ravi.id)
    assets.return_(db, t.hr, a, "good")
    return a


# ─────────────────────────────────────────────────────────────── 11 the pension administrator's notice

def test_a_retirement_notice_says_normal_and_the_statement_is_due_5_working_days_later(db):
    t = team(db)
    last = TODAY + timedelta(days=20)
    t.ravi.date_of_birth = last.replace(year=last.year - 60)
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "retirement", "Retirement age", last)
    api = client(db, {"u": t.hr})
    r = api.post(f"/api/exits/{c.id}/pension-notice", json={"plan_number": "PL-445"})
    assert r.status_code == 200, r.text
    v = r.json()
    db.refresh(c)
    doc = db.get(Document, c.letters["pension_notice"])
    assert doc.document_type == "pension_exit_notice" and doc.status == "draft"           # HR's, never published
    assert "Retirement: normal" in doc.html_content and last.strftime("%d %B %Y") in doc.html_content
    assert "PL-445" in doc.html_content and v["pension"]["type"] == "retirement_normal"
    due = exit_details.due_after(db, t.ravi, exits.today_for(db, t.ravi), 5)
    step = tasks(c)[exit_details.STATEMENT_STEP]
    assert step.due_date == due and v["pension"]["statement_due"] == due.isoformat() and step.owner == "hr"
    assert journeys.run_daily(db, today=due)["reminders"] >= 1                           # the owner is reminded
    assert "Task due today" in told(db, t.hr)
    exits.change_last_day(db, c, t.hr, last + timedelta(days=3), None)                  # keeps its own day
    assert tasks(c)[exit_details.STATEMENT_STEP].due_date == due
    assert api.post(f"/api/documents/{doc.id}/publish").status_code in (404, 409)        # never to the person
    exits.save_settings(db, {"pension_statement_days": 7})
    assert api.post(f"/api/exits/{c.id}/pension-notice", json={"member_type": "retirement_late"}).status_code == 200
    db.refresh(c)
    assert c.letters["pension"]["type"] == "retirement_late"
    assert tasks(c)[exit_details.STATEMENT_STEP].due_date == exit_details.due_after(
        db, t.ravi, exits.today_for(db, t.ravi), 7)
    assert sum(1 for x in c.journey.tasks if x.title == exit_details.STATEMENT_STEP) == 1
    assert api.post(f"/api/exits/{c.id}/pension-notice", json={"member_type": "holiday"}).status_code == 422
    with pytest.raises(HTTPException):
        exits.save_settings(db, {"pension_statement_days": 0})


def test_the_member_exit_type_follows_the_kind_and_the_age(db):
    t = team(db)
    last = TODAY + timedelta(days=10)
    t.ravi.date_of_birth = last.replace(year=last.year - 57)
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "retirement", "Early", last)
    assert exit_details.member_exit_type(db, c) == "retirement_early"
    for kind, want in (("redundancy", "redundancy"), ("termination", "dismissal"), ("death", "death"),
                       ("absconding", "dismissal"), ("resignation", "resignation")):
        assert exit_details.KIND_TO_MEMBER[kind] == want


# ─────────────────────────────────────────────────────────────── 12 the exit interview form

def test_a_six_section_form_is_filled_and_older_interviews_keep_theirs(db):
    t = team(db)
    old = exits.resign(db, t.boss, "career_growth", None, None)
    exits.save_interview(db, old, t.boss, {"main_reason": "better_pay", "ratings": {"manager": 4}})
    exits.save_settings(db, {"interview_form": exit_details.SOP_INTERVIEW_FORM})
    form = exits.settings_of(db)["interview_form"]
    assert [s["title"] for s in form["sections"]] == ["Reasons for Leaving", "The Job", "Remuneration and Benefits",
                                                     "The Company", "Supervisor / Manager", "Senior Management"]
    assert form["sections"][1]["scale"] == ["Strongly Disagree", "Disagree", "Agree", "Strongly Agree"]
    assert exit_details.form_for(db, old) is None                                       # saved before: five ratings
    c = exits.resign(db, t.ravi, None, "Moving to another city", None)
    api = client(db, {"u": t.ravi})
    me = api.get("/api/exits/me").json()["exit"]
    assert me["interview_form"]["sections"][0]["options"][0] == "Higher salary"
    body = {"answers": {"reasons": {"choices": ["Higher salary", "Other", "Not an option"], "other": "Long commute"},
                        "job": {"ratings": {"0": 4, "1": 2}, "comments": "More training"},
                        "senior": {"comments": "Listen more"}}, "would_return": True, "anonymous": False}
    bad = {"answers": {"job": {"ratings": {"0": 5}}}}
    assert api.post(f"/api/exits/{c.id}/interview", json=bad).status_code == 422          # a four-point scale
    r = api.post(f"/api/exits/{c.id}/interview", json=body)
    assert r.status_code == 200, r.text
    iv = r.json()["interview"]
    assert iv["answers"]["reasons"] == {"choices": ["Higher salary", "Other"], "other": "Long commute"}
    assert iv["answers"]["job"] == {"ratings": {"0": 4, "1": 2}, "comments": "More training"}
    assert iv["form"]["sections"][1]["title"] == "The Job"
    exits.save_settings(db, {"interview_form": {}})                                     # back to the five ratings
    assert exits.settings_of(db)["interview_form"] is None
    db.refresh(c)
    assert exit_details.form_for(db, c)["name"] == "Exit Interview Form"                 # kept the form it was given
    hr = client(db, {"u": t.hr})
    assert hr.get(f"/api/exits/{old.id}").json()["interview"]["ratings"] == {"manager": 4}
    s = hr.get("/api/exits/interviews/summary").json()
    job = next(x for x in s["sections"] if x["title"] == "The Job")
    first = next(i for i in job["items"] if i["text"] == "Job was challenging")
    assert first["average"] == 4 and first["count"] == 1 and job["comments"] == 1
    reasons = next(x for x in s["sections"] if x["title"] == "Reasons for Leaving")
    assert {i["text"]: i["count"] for i in reasons["items"]}["Higher salary"] == 1
    assert s["average"]["manager"] == 4                                                  # the old one still counts


def test_hr_form_is_checked(db):
    bad = {"sections": [{"title": "J", "kind": "scale", "scale": ["Yes"], "statements": []},
                        {"title": "Why", "kind": "choices", "options": ["A", "A"]}, {"title": "Odd", "kind": "x"}]}
    with pytest.raises(HTTPException) as e:
        exits.save_settings(db, {"interview_form": bad})
    where = {".".join(str(p) for p in x["loc"][1:]) for x in e.value.detail}
    assert {"interview_form.sections.0.title", "interview_form.sections.0.scale", "interview_form.sections.0.statements",
            "interview_form.sections.1.options", "interview_form.sections.2.kind"} <= where
    assert exits.settings_of(db)["interview_form"] is None


# ─────────────────────────────────────────────────────────────── 13 the separation checklist and the SOP's items

def test_the_person_signs_the_checklist_and_the_copy_is_on_the_case_and_in_their_documents(db, quiet):
    t = team(db)
    c = exits.resign(db, t.ravi, None, "Moving to another city", None)
    exits.approve(db, c, t.hr, TODAY + timedelta(days=40), "waived", None)
    returned_laptop(db, t, c)
    titles = set(tasks(c))
    assert {s["title"] for s in exits.EXIT_STEPS_80} - {"Redundancy meeting with the manager",
                                                       "Redundancy meeting with HR", exit_details.EMAILED_STEP,
                                                       exit_details.NOTICE_STEP} <= titles
    assert tasks(c)[exits.HEALTH_CARD_STEP].help.startswith("Destroyed")                 # no cover after a resignation
    api = client(db, {"u": t.hr})
    r = api.post(f"/api/exits/{c.id}/checklist")
    assert r.status_code == 200, r.text
    db.refresh(c)
    req = db.get(SignRequest, c.letters["checklist"]["request_id"])
    assert req.status == "sent" and req.signers[0].employee_id == t.ravi.id and not req.signer_download
    assert "Dell Latitude" in req.html and "SN-77" in req.html and "Collect the toll pass" in req.html
    assert r.json()["checklist"]["status"] == "sent"
    again = api.post(f"/api/exits/{c.id}/checklist")                                     # a new one replaces it
    db.refresh(c)
    assert again.status_code == 200 and db.get(SignRequest, req.id).status == "cancelled"
    req = db.get(SignRequest, c.letters["checklist"]["request_id"])
    esign.sign(db, req, req.signers[0], t.ravi.name, esign_png(), ip="1.1.1.1", agent="t", verified_by="sign_in",
               verified_at=None, base="https://hr.example.test")
    db.refresh(c)
    doc = db.get(Document, c.letters["separation_checklist"])
    assert doc.document_type == "separation_checklist" and doc.status == "published" and doc.employee_id == t.ravi.id
    assert tasks(c)[exits.CHECKLIST_STEP].status == "done"
    assert tasks(c)[exits.CHECKLIST_STEP].evidence["document_id"] == doc.id
    mine = client(db, {"u": t.ravi}).get("/api/exits/me").json()["exit"]
    assert mine["checklist"]["document_id"] == doc.id and mine["checklist"]["status"] == "completed"
    assert "Separation checklist signed" in told(db, t.hr2)


def esign_png():
    from app.services import candidates
    return candidates.drawing_bytes(SIG)


def test_no_checklist_for_a_death_or_before_the_release_and_the_health_card_is_kept_on_cover(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Role closed", TODAY + timedelta(days=20),
                          confidential=True)
    with pytest.raises(AppError) as e:
        exit_details.send_checklist(db, c, t.hr)
    assert e.value.code == "exit_confidential"
    assert exits.HOME_SECURITY_STEP not in tasks(c)                                      # waits for the release
    exits.release(db, c, t.hr)
    assert exits.HOME_SECURITY_STEP in tasks(c)
    assert tasks(c)[exits.HEALTH_CARD_STEP].help.startswith("Kept: health cover runs to")
    boss = make_employee(db, "Gone")
    d = exits.start_by_hr(db, t.hr, boss, "death", None, TODAY - timedelta(days=1))
    with pytest.raises(AppError) as e:
        exit_details.send_checklist(db, d, t.hr)
    assert e.value.code == "checklist_not_for_kind"


# ─────────────────────────────────────────────────────────────── 14 redundancy: two meetings, counselling

def test_a_redundancy_meets_the_manager_first_then_hr_and_gets_the_counselling_information(db, quiet):
    t = team(db)
    exits.save_settings(db, {"counselling_text": "Free counselling: call 555-0100.\n\nFinancial advice on request."})
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Role closed", TODAY + timedelta(days=45))
    steps = tasks(c)
    assert steps["Redundancy meeting with the manager"].sort < steps["Redundancy meeting with HR"].sort
    assert steps["Redundancy meeting with the manager"].due_date < steps["Redundancy meeting with HR"].due_date
    doc = db.get(Document, c.letters["counselling"])                                    # shared when it opened
    assert doc.document_type == "counselling_information" and doc.status == "published"
    assert "555-0100" in doc.html_content and steps[exit_details.COUNSELLING_STEP].status == "done"
    assert "Counselling and support" in told(db, t.ravi)
    mine = client(db, {"u": t.ravi}).get("/api/exits/me").json()["exit"]
    assert mine["counselling"]["document_id"] == doc.id and "555-0100" in mine["counselling"]["text"]
    api = client(db, {"u": t.hr})
    at = datetime.combine(TODAY + timedelta(days=2), time(10))
    hr_body = {"at": (at + timedelta(days=1)).isoformat(), "minutes": 45, "place": "HR room", "send": True}
    r = api.put(f"/api/exits/{c.id}/meetings/hr", json=hr_body)
    assert r.status_code == 409 and r.json()["code"] == "manager_meeting_first"
    r = api.put(f"/api/exits/{c.id}/meetings/manager", json={"at": at.isoformat(), "minutes": 30, "send": True})
    assert r.status_code == 200, r.text
    assert r.json()["meetings"]["manager"]["host_id"] == t.boss.id and r.json()["meetings"]["manager"]["sent_at"]
    early = {**hr_body, "at": (at - timedelta(hours=1)).isoformat()}
    assert api.put(f"/api/exits/{c.id}/meetings/hr", json=early).status_code == 422       # not before the manager's
    quiet.emails.clear()
    r = api.put(f"/api/exits/{c.id}/meetings/hr", json=hr_body)
    assert r.status_code == 200 and r.json()["meetings"]["hr"]["sent_at"]
    assert any(e[2] and e[2][0][0] == "hr-meeting.ics" for e in quiet.emails)
    late = {"at": (at + timedelta(days=2)).isoformat(), "minutes": 30}
    assert api.put(f"/api/exits/{c.id}/meetings/manager", json=late).status_code == 422   # not after HR's
    other = exits.resign(db, t.boss, "career_growth", None, None)
    assert api.put(f"/api/exits/{other.id}/meetings/manager", json=late).status_code == 409


def test_a_confidential_redundancy_shares_counselling_at_the_release_and_the_file_is_added(db):
    t = team(db)
    api = client(db, {"u": t.hr})
    r = api.post("/api/exits/settings/counselling-file", files={"file": ("help.pdf", _pdf("Outplacement desk"),
                                                                          "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["counselling"]["file"]["name"] == "help.pdf" and "stored" not in r.json()["counselling"]["file"]
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Role closed", TODAY + timedelta(days=20),
                          confidential=True)
    assert "counselling" not in (c.letters or {})
    exits.release(db, c, t.hr)
    db.refresh(c)
    doc = db.get(Document, c.letters["counselling"])
    from pypdf import PdfReader
    import io
    from app.services import filestore
    assert len(PdfReader(io.BytesIO(filestore.read(doc.file_path))).pages) >= 2         # the letter, then the file
    assert api.delete("/api/exits/settings/counselling-file").json()["counselling"]["file"] is None
    assert api.post(f"/api/exits/{c.id}/counselling").json()["code"] == "counselling_not_set"


def _pdf(text: str) -> bytes:
    from app.services import document_service
    return document_service.html_to_pdf(f"<html><body><p>{text}</p></body></html>")


# ─────────────────────────────────────────────────────────────── 15 abandonment: the confirmations first

def test_an_absence_alert_needs_the_managers_and_next_of_kins_confirmation_before_the_exit(db):
    t = team(db)
    a = ExitAlert(employee_id=t.ravi.id, kind="abandonment", on_date=TODAY - timedelta(days=5), days=4)
    db.add(a)
    db.commit()
    api = client(db, {"u": t.hr})
    r = api.post(f"/api/exits/alerts/{a.id}/start", json={})
    assert r.status_code == 409 and r.json()["code"] == "confirmations_needed"
    when = datetime.combine(TODAY - timedelta(days=1), time(11, 30)).isoformat()
    future = datetime.combine(TODAY + timedelta(days=2), time(9)).isoformat()
    url = f"/api/exits/alerts/{a.id}/confirmations"
    assert api.put(f"{url}/manager", json={"name": "Boss", "at": future, "how": "phone"}).status_code == 422
    assert api.put(f"{url}/manager", json={"name": "Boss", "at": when, "how": "pigeon"}).status_code == 422
    assert api.put(f"{url}/stranger", json={"name": "X Y", "at": when, "how": "phone"}).status_code == 422
    r = api.put(f"{url}/manager", json={"name": "Boss", "at": when, "how": "in_person", "note": "Not seen on site"})
    assert r.status_code == 200 and r.json()["confirmations"]["manager"]["by_name"] == t.hr.name
    assert api.post(f"/api/exits/alerts/{a.id}/start", json={}).json()["code"] == "confirmations_needed"
    r = api.put(f"{url}/kin", json={"name": "Sita", "relation": "Wife", "at": when, "how": "phone"})
    assert r.status_code == 200
    r = api.post(f"/api/exits/alerts/{a.id}/start", json={})
    assert r.status_code == 201, r.text
    v = api.get(f"/api/exits/{r.json()['exit_id']}").json()
    assert set(v["alert"]["confirmations"]) == {"manager", "kin"} and v["kind"] == "absconding"
    retire = ExitAlert(employee_id=t.boss.id, kind="retirement", on_date=TODAY + timedelta(days=60))
    db.add(retire)
    db.commit()
    assert api.put(f"/api/exits/alerts/{retire.id}/confirmations/kin",
                   json={"name": "Sita", "at": when, "how": "phone"}).json()["code"] == "not_abandonment"


# ─────────────────────────────────────────────────────────────── 16 final documents by e-mail; a death

def test_an_absconders_final_documents_go_by_e_mail_as_well(db, quiet):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "absconding", "Stopped coming", TODAY - timedelta(days=3))
    api = client(db, {"u": t.hr})
    r = api.post(f"/api/exits/{c.id}/email-documents", json={})
    assert r.status_code == 409 and r.json()["code"] == "no_documents"
    exits.make_settlement(db, c, t.hr, "Gone")
    s = db.get(FinalSettlement, c.settlement_id)
    s.status = "approved"
    db.commit()
    exit_playbooks.final_letter(db, s, t.hr)
    assert api.post(f"/api/exits/{c.id}/email-documents", json={"to": "not-an-address"}).status_code == 422
    quiet.emails.clear()
    r = api.post(f"/api/exits/{c.id}/email-documents", json={"to": "ravi.home@example.com"})
    assert r.status_code == 200, r.text
    to, event, files = quiet.emails[-1]
    assert to == "ravi.home@example.com" and event == "exit_documents" and files[0][0].startswith("final_settlement")
    assert r.json()["emailed"]["names"] == ["Final settlement letter"]
    db.refresh(c)
    assert tasks(c)[exit_details.EMAILED_STEP].status == "done"


def test_a_deaths_fnf_follows_the_nominees_shares_and_the_notice_is_e_mailed_when_shown(db, quiet, monkeypatch):
    from app.services import central_settings, messaging
    t = team(db)
    cand = Candidate(name=t.ravi.name, phone="9800000009", status="hired", employee_id=t.ravi.id,
                     location_id=office(db).id, designation="Operator", joining_date=TODAY - timedelta(days=400))
    db.add(cand)
    db.flush()
    db.add(Preboarding(candidate_id=cand.id, sections={}, data={"nominees": {"nominees": [
        {"name": "Sita", "relation": "Wife", "share": 60}, {"name": "Arjun", "relation": "Son", "share": 40}]}}))
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "death", None, TODAY - timedelta(days=1))
    api = client(db, {"u": t.hr}, exit_routes.router, compliance_routes.router)
    v = api.get(f"/api/exits/{c.id}").json()
    assert [n["share"] for n in v["nominees"]["on_file"]] == [60, 40]
    body = {"nominees": v["nominees"]["on_file"]}
    assert api.put(f"/api/exits/{c.id}/payee-split", json=body).json()["code"] == "settlement_needed"
    exits.make_settlement(db, c, t.hr, "The family asked to settle now")
    bad = {"nominees": [{"name": "Sita", "relation": "Wife", "share": 60}, {"name": "Arjun", "share": 30}]}
    assert api.put(f"/api/exits/{c.id}/payee-split", json=bad).status_code == 422          # 90 %
    r = api.put(f"/api/exits/{c.id}/payee-split", json=body)
    assert r.status_code == 200, r.text
    s = db.get(FinalSettlement, c.settlement_id)
    assert s.payee["name"] == "Sita" and [n["name"] for n in s.payee["nominees"]] == ["Sita", "Arjun"]
    for i in s.items:                                                    # no open decision in the way of approval
        i.pop("pending_decision", None)
    s.items = list(s.items)
    db.commit()
    r = client(db, {"u": t.hr2}, compliance_routes.router).post(f"/api/compliance/settlements/{s.id}/approve")
    assert r.status_code == 200, r.text
    db.refresh(s)
    lines = s.payee["nominees"]
    assert round(sum(n["amount"] for n in lines), 2) == round(s.total, 2)
    assert lines[0]["amount"] == round(s.total * 0.6, 2)
    db.refresh(c)
    letter = db.get(Document, c.letters["final"])
    assert "Arjun" in letter.html_content and "nominees by their shares" in letter.html_content
    assert api.put(f"/api/exits/{c.id}/payee-split", json=body).status_code == 409         # approved: fixed
    mailed = []
    monkeypatch.setattr(central_settings, "email_ready", lambda db=None: True)
    monkeypatch.setattr(messaging, "email_many_later", lambda to, subject, body: mailed.append((list(to), subject)))
    t.boss.email, t.hr2.email = "boss@example.com", "hr2@example.com"
    db.commit()
    post = db.get(FeedPost, c.letters["notice_post"])
    feed.set_post_hidden(db, t.hr, post.id, False)                       # shown in the feed: e-mailed to all staff
    assert len(mailed) == 1 and "boss@example.com" in mailed[0][0] and t.ravi.email not in mailed[0][0]
    assert mailed[0][1].startswith("In memory of")
    db.refresh(c)
    assert c.letters["notice_emailed"]["count"] == len(mailed[0][0])
    assert tasks(c)[exit_details.NOTICE_STEP].status == "done"
    r = api.post(f"/api/exits/{c.id}/death-notice/show")                 # once only
    assert r.status_code == 200 and len(mailed) == 1


def test_split_is_only_for_a_death(db):
    t = team(db)
    c = exits.resign(db, t.ravi, None, "Moving to another city", None)
    with pytest.raises(AppError) as e:
        exit_details.save_split(db, c, t.hr, [{"name": "Sita", "share": 100}])
    assert e.value.code == "split_not_for_kind"
    assert exit_details.split_lines(100.01, [{"name": "A", "share": 33.33}, {"name": "B", "share": 33.33},
                                             {"name": "C", "share": 33.34}])[-1]["amount"] == 33.35


# ─────────────────────────────────────────────────────────────── D17 the fixed asset transfer notice

def test_the_fixed_asset_notice_lists_the_returned_assets_for_finance(db, quiet):
    t = team(db)
    money = make_employee(db, "Finny")
    money.email = "finny@example.com"
    owners(db, finance=money)
    c = exits.resign(db, t.ravi, None, "Moving to another city", None)
    exits.approve(db, c, t.hr, TODAY + timedelta(days=40), "waived", None)
    a = returned_laptop(db, t, c)
    held = laptop(db, t.hr, serial="SN-99")
    assets.assign(db, t.hr, held, t.ravi.id)
    quiet.emails.clear()
    r = client(db, {"u": t.hr}).post(f"/api/exits/{c.id}/fixed-asset-notice")
    assert r.status_code == 200, r.text
    db.refresh(c)
    doc = db.get(Document, c.letters["fixed_asset_notice"])
    assert doc.document_type == "fixed_asset_notice" and doc.status == "draft"
    assert a.tag in doc.html_content and "SN-77" in doc.html_content and "Good" in doc.html_content
    assert "SN-99" in doc.html_content and "Still held" in doc.html_content
    step = tasks(c)[exit_details.FIXED_ASSET_STEP]
    assert step.status == "done" and step.evidence["document_id"] == doc.id
    assert "Fixed asset transfer notice" in told(db, money)
    assert quiet.emails[-1][0] == "finny@example.com" and quiet.emails[-1][2][0][0] == doc.filename


# ─────────────────────────────────────────────────────────────── 17 who may

def test_without_the_hr_permission_nothing_changes(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Role closed", TODAY + timedelta(days=30))
    a = ExitAlert(employee_id=t.boss.id, kind="abandonment", on_date=TODAY - timedelta(days=5), days=4)
    db.add(a)
    db.commit()
    when = datetime.combine(TODAY - timedelta(days=1), time(9)).isoformat()
    calls = [("post", f"/api/exits/{c.id}/pension-notice", {}), ("post", f"/api/exits/{c.id}/checklist", None),
             ("post", f"/api/exits/{c.id}/fixed-asset-notice", None), ("post", f"/api/exits/{c.id}/counselling", None),
             ("put", f"/api/exits/{c.id}/meetings/manager", {"at": f"{TODAY + timedelta(days=1)}T10:00"}),
             ("post", f"/api/exits/{c.id}/email-documents", {}), ("post", f"/api/exits/{c.id}/death-notice/show", None),
             ("put", f"/api/exits/{c.id}/payee-split", {"nominees": []}),
             ("put", f"/api/exits/alerts/{a.id}/confirmations/manager", {"name": "Boss", "at": when, "how": "phone"}),
             ("put", "/api/exits/settings", {"pension_statement_days": 9}),
             ("get", "/api/exits/interview-templates", None)]
    before = (dict(c.letters or {}), exits.settings_of(db)["pension_statement_days"])
    for who in (t.ravi, t.boss):
        api = client(db, {"u": who})
        for verb, url, body in calls:
            r = getattr(api, verb)(url, **({"json": body} if body is not None else {}))
            assert r.status_code in (403, 404), (who.name, url, r.status_code)
    db.refresh(c)
    db.refresh(a)
    assert (dict(c.letters or {}), exits.settings_of(db)["pension_statement_days"]) == before and not a.confirmations
    helper = make_employee(db, "Asha", role="admin")
    helper.hr_role = "assistant"                                         # HR without pay access
    db.commit()
    r = client(db, {"u": helper}).post(f"/api/exits/{c.id}/pension-notice", json={})
    assert r.status_code == 403 and "pension_notice" not in (db.get(ExitCase, c.id).letters or {})


def test_a_restricted_exit_keeps_its_new_papers_from_other_hr(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "termination", "Misconduct", TODAY + timedelta(days=10),
                          confidential=True)
    exits.release(db, c, t.hr)
    case_access.save(db, "exit", c.id, t.hr, True, [t.hr.id], "Need to know only, the board asked")
    other = client(db, {"u": t.hr2}, exit_routes.router, esign_routes.router)
    assert other.post(f"/api/exits/{c.id}/pension-notice", json={}).status_code == 404
    assert other.post(f"/api/exits/{c.id}/checklist").status_code == 404
    named = client(db, {"u": t.hr})
    assert named.post(f"/api/exits/{c.id}/pension-notice", json={}).status_code == 200
    assert named.post(f"/api/exits/{c.id}/checklist").status_code == 200
    db.refresh(c)
    rid = c.letters["checklist"]["request_id"]
    hidden = {d.id for d in exit_extras.hidden_letters(db, t.hr2)}
    assert c.letters["pension_notice"] in hidden and exit_extras.hidden_sign_requests(db, t.hr2) == {rid}
    assert exit_extras.hidden_sign_requests(db, t.hr) == set()
    assert other.get(f"/api/agreements/{rid}").status_code == 404
    assert all(x["id"] != rid for x in other.get("/api/agreements").json()["items"])
