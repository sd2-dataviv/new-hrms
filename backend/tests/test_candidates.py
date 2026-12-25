"""Phase 11 B: joiners, offers and the candidate's link (OTP, typed-name acceptance).

    pytest tests/test_candidates.py -v
"""
import os
from datetime import date, datetime, timedelta

import pytest
from starlette.exceptions import HTTPException  # also catches AppError (e.g. otp_recently_sent)

from app.models.candidate import Candidate, CandidateLink
from app.models.location import Location
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.services import candidates as svc
from app.services import messaging
from signing import company_signs
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def setup(db):
    hr = make_employee(db, "Hr", role="admin")
    site = Location(name="Pune", timezone="Asia/Kolkata")
    db.add(site)
    db.commit()
    c = Candidate(name="Ravi Kumar", phone="+919876500001", location_id=site.id, designation="Welder",
                  pay_basis="daily", pay_rate=650, joining_date=date.today() + timedelta(days=10))
    db.add(c)
    db.commit()
    return hr, site, c


def sent(db, hr, c):
    o = svc.make_offer(db, c, hr, "Bring your ID", 7)
    company_signs(db, o, hr)
    out = svc.send_offer(db, o, hr, "https://hr.example")
    return o, out["link"].rsplit("/", 1)[1], out


def code_of(db, c):
    return db.query(MessageLog).filter_by(candidate_id=c.id, event="candidate_otp").order_by(MessageLog.id.desc()).first().body[:6]


def test_duplicates_are_found_by_phone_and_email(db):
    hr, site, c = setup(db)
    ravi = make_employee(db, "Old Ravi")
    ravi.phone, ravi.is_active = "98765 00001", False
    db.commit()
    d = svc.duplicates(db, "+91 98765-00001", None)
    assert [x["name"] for x in d["candidates"]] == ["Ravi Kumar"] and [x["name"] for x in d["former"]] == ["Old Ravi"]
    assert svc.duplicates(db, "+919876500001", None, exclude_id=c.id)["candidates"] == []
    assert svc.duplicates(db, "12", None) == {"candidates": [], "employees": [], "former": []}


def test_an_offer_is_sent_as_a_link_and_a_new_one_replaces_it(db):
    hr, site, c = setup(db)
    o, token, out = sent(db, hr, c)
    assert c.status == "offered" and o.status == "sent" and out["otp_required"] is True
    assert "650 per day" in o.html and "Ravi Kumar" in o.html and len(o.html_sha256) == 64
    # a daily-paid worker's letter: pay in words, not a monthly CTC table; no fixed weekdays or placeholders
    assert "Cost to Company" not in o.html and "Monday to Friday" not in o.html and "organisation</b>" not in o.html
    assert "accept it online by" in o.html and "Pune" in o.html and "reporting to HR Manager" not in o.html
    msg = db.query(MessageLog).filter_by(candidate_id=c.id, event="offer_sent").one()
    assert out["link"] in msg.body and msg.status == "test"
    assert svc.link(db, token, "offer").offer_id == o.id
    o2 = svc.make_offer(db, c, hr, None, 7)                                       # a new version
    assert o.status == "withdrawn" and o2.version == 2
    with pytest.raises(HTTPException) as e:
        svc.link(db, token, "offer")
    assert e.value.status_code == 410                                             # the old link is replaced
    with pytest.raises(HTTPException) as e:
        svc.link(db, "nope", "offer")
    assert e.value.status_code == 404


def test_the_code_rules(db, monkeypatch):
    hr, site, c = setup(db)
    o, token, _ = sent(db, hr, c)
    l = svc.link(db, token, "offer")
    out = svc.send_otp(db, l)
    assert out["sent_to"].endswith("0001") and "•" in out["sent_to"]
    with pytest.raises(HTTPException) as e:
        svc.send_otp(db, l)                                                       # again at once
    assert e.value.status_code == 429 and "seconds" in e.value.detail
    code = code_of(db, c)
    with pytest.raises(HTTPException) as e:
        svc.verify_otp(db, l, "000000" if code != "000000" else "111111")
    assert e.value.status_code == 422 and "4 tries left" in e.value.detail[0]["msg"]
    session = svc.verify_otp(db, l, code)
    svc.check_session(db, l, session)
    assert svc.send_otp(db, l)["otp_required"] is True        # that code was used: a new one at once (another phone)
    with pytest.raises(HTTPException):
        svc.verify_otp(db, l, code)                                               # a code works once
    with pytest.raises(HTTPException) as e:
        svc.check_session(db, l, session[:-1] + ("0" if session[-1] != "0" else "1"))
    assert e.value.status_code == 401

    code = code_of(db, c)
    l.otp_sent_at = datetime.utcnow() - timedelta(minutes=2)
    svc.send_otp(db, l)
    for _ in range(4):
        with pytest.raises(HTTPException):
            svc.verify_otp(db, l, "999999" if code_of(db, c) != "999999" else "888888")
    with pytest.raises(HTTPException) as e:
        svc.verify_otp(db, l, "999999" if code_of(db, c) != "999999" else "888888")
    assert e.value.status_code == 429 and l.locked_until is not None              # 5 wrong: locked


def test_accepting_needs_the_typed_name_and_makes_a_signed_pdf(db):
    hr, site, c = setup(db)
    o, token, _ = sent(db, hr, c)
    l = svc.link(db, token, "offer")
    with pytest.raises(HTTPException) as e:
        svc.accept(db, l, "Ravi", "1.2.3.4", "test")
    assert e.value.status_code == 422
    svc.accept(db, l, "  ravi   KUMAR ", "1.2.3.4", "Mozilla/5.0")
    assert o.status == "accepted" and c.status == "accepted" and o.signature["ip"] == "1.2.3.4"
    path = os.path.join(svc.OFFERS_DIR, o.pdf_file)
    from app.services import filestore
    assert os.path.exists(path) and filestore.read(path)[:4] == b"%PDF" and len(o.pdf_sha256) == 64
    assert open(path, "rb").read(8) == b"HRMSENC1"                         # 28 O: encrypted on disk
    assert db.query(Notification).filter_by(employee_id=hr.id, title="Offer accepted").count() == 1
    with pytest.raises(HTTPException) as e:
        svc.accept(db, l, "Ravi Kumar", None, None)
    assert e.value.status_code == 409
    assert svc.link(db, token, "offer").offer.status == "accepted"                # still opens, to see it
    os.remove(path)


def test_declining_and_expiry(db):
    hr, site, c = setup(db)
    o, token, _ = sent(db, hr, c)
    svc.decline(db, svc.link(db, token, "offer"), "Joined elsewhere")
    assert c.status == "declined" and o.decline_reason == "Joined elsewhere"
    o2, token2, _ = sent(db, hr, c)
    o2.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    assert svc.expire_offers(db) == 1 and o2.status == "expired" and c.status == "expired"
    with pytest.raises(HTTPException) as e:
        svc.link(db, token2, "offer")
    assert e.value.status_code == 410


def test_with_messaging_off_the_link_alone_opens_it(db):
    hr, site, c = setup(db)
    messaging.save_settings(db, {"provider": "off"})
    o, token, out = sent(db, hr, c)
    assert out["otp_required"] is False and out["message"] == "off"
    l = svc.link(db, token, "offer")
    assert svc.send_otp(db, l)["otp_required"] is False
    svc.check_session(db, l, None)                                                # no code needed
    svc.accept(db, l, "Ravi Kumar", None, None)
    assert o.signature["phone"] is None
    os.remove(os.path.join(svc.OFFERS_DIR, o.pdf_file))


def test_an_intern_gets_the_internship_letter(db):
    hr, site, c = setup(db)
    mentor = make_employee(db, "Meera Mentor", role="manager")
    c.employment_type, c.pay_basis, c.monthly_salary, c.pay_rate = "intern", "stipend", 8000, None
    c.internship_track, c.internship_end, c.mentor_id = "intern", c.joining_date + timedelta(days=89), mentor.id
    c.college = {"name": "COEP Pune", "course": "B.Tech Mechanical"}
    db.commit()
    o = svc.make_offer(db, c, hr, None, 7)
    h = o.html
    assert "LETTER OF INTERNSHIP" in h and "stipend of INR 8,000 per month" in h and "Meera Mentor" in h
    assert "COEP Pune" in h and "about 3 months" in h and "Cost to Company" not in h and "probation" not in h.lower()
    assert svc.pay_parts(o.terms) == {"amount": 8000, "currency": "INR", "per": "month", "monthly_estimate": None,
                                      "days_per_month": None, "stipend": True}
    c.pay_basis, c.monthly_salary, c.internship_track = "unpaid", None, "apprentice"
    db.commit()
    h2 = svc.make_offer(db, c, hr, None, 7).html
    assert "LETTER OF APPRENTICESHIP" in h2 and "Apprentices Act, 1961" in h2 and "is unpaid" in h2
    assert svc.pay_parts(svc.terms_of(db, c))["per"] == "unpaid"


def test_an_employee_offered_a_job_is_a_conversion(db):
    hr, site, c = setup(db)
    intern = make_employee(db, "Ravi Intern")
    intern.phone = c.phone
    db.commit()
    assert [x["name"] for x in svc.duplicates(db, c.phone, None, exclude_id=c.id)["employees"]] == ["Ravi Intern"]
    assert svc.duplicates(db, c.phone, None, exclude_id=c.id, same_person_id=intern.id)["employees"] == []
    assert not svc.is_conversion(c)
    c.rejoin_of_id = intern.id
    db.commit()
    db.refresh(c)
    assert svc.is_conversion(c)
    intern.is_active = False                                       # someone who left: a rejoiner, with pre-boarding
    db.commit()
    db.refresh(c)
    assert not svc.is_conversion(c)


def test_the_answer_day_never_runs_past_the_joining_day(db):
    """Round 3 tester: joining 9 Dec, the offer said 'answer by 15 December'."""
    from zoneinfo import ZoneInfo
    hr, site, c = setup(db)
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    c.joining_date = today + timedelta(days=1)
    db.commit()
    o = svc.make_offer(db, c, hr, None, 7)
    end = o.expires_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Asia/Kolkata"))
    assert (end.date(), end.hour, end.minute) == (c.joining_date, 23, 59)          # the end of the joining day, at the site
    assert c.joining_date.strftime("%d %B %Y") in o.html
    c.joining_date = today + timedelta(days=30)
    db.commit()
    o = svc.make_offer(db, c, hr, None, 7)
    end = o.expires_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Asia/Kolkata"))
    from app.services import recruit_core
    ent = svc.entity_of(db, c)                                                     # §70: working days at the site
    assert end.date() == recruit_core.working_days_after(db, ent.id if ent else None, c.location_id, today, 7)
    c.joining_date = today - timedelta(days=1)
    db.commit()
    with pytest.raises(HTTPException) as e:
        svc.make_offer(db, c, hr, None, 7)
    assert e.value.status_code == 409 and "has passed" in e.value.detail
