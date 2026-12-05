"""Roadmap 29 A: the rest of the workers' texts in Hindi / Arabic (help categories, notifications, month names).

    pytest tests/test_29a_language.py -v
"""
import pytest

from app.models.helpdesk import HelpCategory
from app.services import helpdesk, messaging
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_seeded_help_categories_come_in_the_viewers_language(db):
    helpdesk.ensure_defaults(db)
    pay = db.query(HelpCategory).filter(HelpCategory.name == "Payroll").one()
    assert helpdesk.category_view(pay, lang="hi")["name"] == "वेतन"
    assert helpdesk.category_view(pay, lang="ar")["description"].startswith("الراتب")
    assert helpdesk.category_view(pay)["name"] == "Payroll"                       # English as it is
    pay.description = "Salary and loans"                                          # HR changed it: kept
    assert helpdesk.category_view(pay, lang="hi")["description"] == "Salary and loans"


def test_hr_gives_their_own_category_a_hindi_name(db):
    c = HelpCategory(name="Canteen", owners={}, response_minutes=60, resolution_minutes=600, sort=9,
                     i18n={"hi": {"name": "कैंटीन", "description": "खाना और चाय"}})
    db.add(c)
    db.commit()
    assert helpdesk.cat_text(c, "hi") == ("कैंटीन", "खाना और चाय")
    assert helpdesk.cat_text(c, "ar") == ("Canteen", None)                       # no Arabic: English


def test_more_worker_notifications_in_their_language(db):
    ravi = make_employee(db, "Ravi")
    ravi.language = "hi"
    db.commit()
    t, m = messaging.in_app(db, ravi.id, "doc_rejected", "Document not accepted", "Passport: blurred",
                            {"doc_kind": "passport", "note": "photo blurred"})
    assert t == "दस्तावेज़ स्वीकार नहीं हुआ" and m.startswith("पासपोर्ट:") and m.endswith("photo blurred")
    t, m = messaging.in_app(db, ravi.id, "compoff_approved", "Comp-off approved", "...",
                            {"date": "29 Nov", "days": "1"})
    assert t == "कॉम्प-ऑफ़ मंज़ूर" and "29 नव॰" in m
    t, _ = messaging.in_app(db, ravi.id, "help_reply", "Reply on your ticket HD-0007", "...", {"number": "HD-0007"})
    assert t == "आपके टिकट HD-0007 पर जवाब"
    assert messaging.in_app(db, ravi.id, "no_such_event", "Hello", "World", {}) == ("Hello", "World")


def test_month_names_follow_the_language():
    assert messaging.local_months("29 Dec – 2 Jan 2027", "hi") == "29 दिस॰ – 2 जन॰ 2027"
    assert messaging.local_months("29 Dec", "ar") == "29 ديسمبر"
    assert messaging.local_months("29 Dec", "en") == "29 Dec"
    text = messaging.render("leave_approved", "ar", {"name": "Mahmoud", "kind": "x", "dates": "21 Dec – 24 Dec"})
    assert "21 ديسمبر – 24 ديسمبر" in text
    assert "Dec" not in messaging.render("shift_changed", "hi", {"name": "R", "shift": "A", "from": "01 Dec 2026"})


def test_survey_close_date_month_in_hindi():
    from datetime import date
    from app.services import surveys
    assert messaging.local_months(surveys._day(date(2026, 12, 9)), "hi").endswith("दिस॰")
