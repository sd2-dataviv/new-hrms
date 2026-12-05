"""Roadmap 28 P, part 4: webhooks for the payroll extras: expense decided / paid, advance requested / decided / paid,
bill approved / paid, a payment batch done and a failed line, a benefits change decided, the appointment letter
signed, a statutory due first overdue (once).

    pytest tests/test_connector_webhooks.py -v
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import app.models.advance  # noqa: F401
import app.models.benefits  # noqa: F401
import app.models.company_seal  # noqa: F401
import app.models.payee  # noqa: F401
import app.models.payout  # noqa: F401
from app.models.integrations import Webhook, WebhookDelivery
from app.services import location_service, payouts, secretbox, webhooks
from test_payouts import approve as approve_batch, with_2step
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
NEW = ["expense.decided", "expense.paid", "advance.requested", "advance.decided", "advance.paid", "bill.approved",
       "bill.paid", "payout.batch_done", "payout.line_failed", "benefit.change_decided", "appointment.signed",
       "statutory_due.overdue"]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(webhooks._pool, "submit", lambda *a, **k: None)          # queued, never sent


def hook(db):
    db.add(Webhook(name="ERP", url="https://erp.example/hook", events=NEW, secret_enc=secretbox.seal("s")))
    db.commit()


def sent(db, event):
    return [d.payload for d in db.query(WebhookDelivery).filter_by(event=event).order_by(WebhookDelivery.id)]


def test_the_new_events_are_listed():
    assert set(NEW) <= set(webhooks.EVENTS)


def test_expense_and_batch_events(db, monkeypatch, tmp_path):
    from app.models.compliance import EmployeeStatutory
    from app.services import expenses
    monkeypatch.setattr(expenses, "FILES_DIR", str(tmp_path))
    monkeypatch.setattr(expenses, "_whatsapp", lambda db, emp, text: None)
    hook(db)
    hr = make_employee(db, "Hr", role="admin")
    checker = make_employee(db, "Checker", role="admin")
    secret = with_2step(db, checker)
    ravi = make_employee(db, "Ravi")
    db.add(EmployeeStatutory(employee_id=ravi.id, bank_account="50100000077", bank_ifsc="HDFC0000123", payment_mode="bank"))
    payouts.save_account(db, hr, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001"})
    c1, c2 = (expenses.create_claim(db, ravi, t) for t in ("Taxi", "Tools"))
    for c in (c1, c2):
        expenses.add_line(db, c, {"date": date(2026, 11, 9), "category": "local_conveyance", "description": "Taxi to site",
                                  "amount": 500})
        expenses.submit(db, c, ravi)
        expenses.hr_decide(db, c, hr, True, None, None, True)
    decided = sent(db, "expense.decided")
    assert [d["claim_id"] for d in decided] == [c1.id, c2.id] and decided[0]["decision"] == "approved"
    assert decided[0]["pay_now"] is True and decided[0]["payable"] == 500
    b = payouts.prepare(db, hr, {"source": "claims", "mode": "file", "trips": False})
    approve_batch(db, checker, secret, b)
    payouts.bank_file(db, hr, b)
    payouts.mark_sent(db, hr, b)
    failed = next(ln for ln in b.lines if ln.claim_id == c2.id)
    payouts.mark_paid(db, hr, b, [{"line_id": failed.id, "reason": "Account closed"}])
    assert [d["claim_id"] for d in sent(db, "expense.paid")] == [c1.id]
    assert [d["line_id"] for d in sent(db, "payout.line_failed")] == [failed.id]
    done = sent(db, "payout.batch_done")
    assert len(done) == 1 and done[0]["status"] == "failures" and done[0]["lines"] == {"paid": 1, "failed": 1}
    payouts.write_off(db, hr, failed, "Paid by cheque")
    assert len(sent(db, "payout.batch_done")) == 1                           # once
    assert [d["claim_id"] for d in sent(db, "expense.paid")] == [c1.id, c2.id]


def test_advance_bill_and_benefit_events(db):
    from test_benefits import family, person, plan
    from test_payees import bill, payee, two
    from test_salary_advances import turn_on, worker
    from app.services import benefits, salary_advances
    hook(db)
    maker, checker = two(db)
    turn_on(db, maker)
    w = worker(db)
    a = salary_advances.ask(db, w, 1000, None)
    salary_advances.approve(db, maker, a)
    assert sent(db, "advance.requested")[0]["advance_id"] == a.id
    assert sent(db, "advance.decided")[0]["decision"] == "approved"
    salary_advances.paid_outside(db, maker, a, "Cash on 10 Nov")
    assert sent(db, "advance.paid")[0]["payment_ref"] == "outside"
    p = payee(db, maker)
    b = bill(db, maker, checker, p, 40_000.0)
    assert sent(db, "bill.approved")[0]["bill_id"] == b.id and sent(db, "bill.approved")[0]["tds"] == b.tds
    hr = make_employee(db, "Hr2", role="admin")
    pl = plan(db, hr)
    e = person(db, "Bene")
    s, = family(db, e, "spouse")
    benefits.ask(db, e, pl, {"reason": "hr", "effective": date(2026, 10, 1), "dependant_ids": [s.id]}, by=hr)
    ch = sent(db, "benefit.change_decided")
    assert ch[0]["status"] == "approved" and ch[0]["members"] == 2


def test_statutory_due_overdue_once(db, monkeypatch):
    from app.models.dues import StatutoryDue
    from app.services import statutory_dues
    hook(db)
    make_employee(db, "Hr", role="admin")
    d = StatutoryDue(kind="pf", state="", year=2026, month=9, amount=5000, due_date=date(2026, 10, 15), status="overdue",
                     reminded=[])
    db.add(d)
    db.commit()
    monkeypatch.setattr(statutory_dues, "refresh", lambda db, y, m: [])
    statutory_dues.remind(db, date(2026, 10, 18))                             # 3 days late: the first overdue step
    statutory_dues.remind(db, date(2026, 10, 21))                             # the next one: no second event
    ev = sent(db, "statutory_due.overdue")
    assert len(ev) == 1 and ev[0]["kind"] == "pf" and ev[0]["unpaid"] == 5000


def test_appointment_signed_event(db, monkeypatch, tmp_path):
    from app.services import candidates as cand
    from app.services import preboarding
    from signing import SIG
    from test_secure_documents import offer
    monkeypatch.setattr(cand, "OFFERS_DIR", str(tmp_path))
    hook(db)
    hr, c, o, token = offer(db)
    o.kind = "appointment"
    db.commit()
    monkeypatch.setattr(preboarding, "appointment", lambda cc: o)
    preboarding.sign_appointment(db, cand.link(db, token, "offer"), "Ravi Kumar", None, None, cand.drawing_bytes(SIG))
    assert sent(db, "appointment.signed")[0]["candidate_id"] == c.id
