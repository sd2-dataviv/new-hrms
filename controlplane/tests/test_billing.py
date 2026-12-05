"""Billing: tax (GST / VAT), the Razorpay webhook signature and events, plan changes (Razorpay mocked, bank
transfer), dunning states and reminders."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta

import httpx
import pytest

from cp import billing, catalog
from cp.db import Client, Invoice, Reminder, RzpPlan
from conftest import make_client


def test_gst_and_vat():
    same = catalog.tax("IN", "KA", "KA", 100000)
    assert [x["name"] for x in same["lines"]] == ["CGST", "SGST"] and same["tax"] == 18000
    other = catalog.tax("IN", "MH", "KA", 100000)
    assert other["lines"] == [{"name": "IGST", "rate": 18, "amount": 18000}]
    assert catalog.tax("AE", None, "KA", 100000)["tax"] == 5000
    assert catalog.tax("SA", None, "KA", 100000)["tax"] == 15000
    assert catalog.tax("QA", None, "KA", 100000)["tax"] == 0
    assert catalog.tax("AE", None, "KA", 100000, "reverse_charge")["tax"] == 0
    assert catalog.currency_of("AE") == "AED" and catalog.currency_of("OM") == "USD" and catalog.payment_of("BH") == "bank_transfer"


def test_amounts_from_a_gross_payment(db):
    c = make_client(db)
    a = billing.amounts(c, "starter", "monthly")
    assert (a["subtotal"], a["tax"], a["total"]) == (499900, 89982, 589882)
    g = billing.amounts(c, "starter", "monthly", gross=589900)
    assert g["subtotal"] + g["tax"] == 589900


def sign(body: bytes, secret="whsec-test"):
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_webhook_signature():
    body = b'{"event":"subscription.charged"}'
    assert billing.verify_webhook(body, sign(body))
    assert not billing.verify_webhook(body, sign(body, "other"))
    assert not billing.verify_webhook(body + b" ", sign(body))        # the raw body, byte for byte
    assert not billing.verify_webhook(body, None)
    assert not billing.verify_webhook(body, sign(body, ""), secret="")


def rzp_mock(log):
    def handler(request: httpx.Request):
        log.append((request.method, request.url.path, json.loads(request.content or b"{}")))
        assert request.headers["authorization"].startswith("Basic ")
        if request.url.path == "/v1/plans":
            return httpx.Response(200, json={"id": "plan_T1"})
        if request.url.path == "/v1/subscriptions":
            return httpx.Response(200, json={"id": "sub_T1", "status": "created", "short_url": "https://rzp.io/i/abc"})
        return httpx.Response(400, json={"error": {"description": "no"}})
    return httpx.MockTransport(handler)


def test_upgrade_india_by_razorpay(db):
    c = make_client(db)
    calls = []
    out = billing.upgrade(db, c, "growth", "monthly", rzp=billing.Razorpay(transport=rzp_mock(calls)))
    assert out == {"kind": "razorpay", "url": "https://rzp.io/i/abc", "subscription": "sub_T1"}
    assert calls[0][2]["item"]["amount"] == 1499900 + 269982 and calls[0][2]["period"] == "monthly"
    assert calls[1][2]["plan_id"] == "plan_T1" and calls[1][2]["notes"] == {"client": "acme", "plan": "growth"}
    billing.upgrade(db, c, "growth", "monthly", rzp=billing.Razorpay(transport=rzp_mock(calls)))
    assert len([x for x in calls if x[1] == "/v1/plans"]) == 1 and db.query(RzpPlan).count() == 1   # the plan reused
    with pytest.raises(billing.BillingError):
        billing.upgrade(db, c, "trial", "monthly", rzp=billing.Razorpay(transport=rzp_mock(calls)))


def event(kind, sub, payment=None):
    body = {"entity": "event", "event": kind, "payload": {"subscription": {"entity": sub}}}
    if payment:
        body["payload"]["payment"] = {"entity": payment}
    return body


def test_webhook_events_activate_charge_and_dedupe(db):
    c = make_client(db, pending_subscription_id="sub_T1", pending_plan="growth")
    sub = {"id": "sub_T1", "status": "active", "notes": {"client": "acme", "plan": "growth"},
           "current_end": int((datetime.utcnow() + timedelta(days=30)).timestamp())}
    assert billing.handle_webhook(db, event("subscription.activated", sub), "evt_1") == "ok"
    assert c.subscription_id == "sub_T1" and c.pending_subscription_id is None
    pay = {"id": "pay_1", "amount": 1769882, "currency": "INR"}
    assert billing.handle_webhook(db, event("subscription.charged", sub, pay), "evt_2") == "ok"
    inv = db.query(Invoice).one()
    assert inv.status == "paid" and inv.total == 1769882 and inv.tax_label == "GST" and inv.rzp_payment_id == "pay_1"
    assert c.plan == "growth" and billing.state_for(db, c) == "active"
    assert billing.handle_webhook(db, event("subscription.charged", sub, pay), "evt_2") == "duplicate"
    assert billing.handle_webhook(db, event("subscription.charged", sub, pay), "evt_3") == "duplicate payment"
    assert billing.handle_webhook(db, event("subscription.halted", {**sub, "status": "halted"}), "evt_4") == "ok"
    assert db.query(Invoice).filter_by(status="issued").count() == 1
    assert billing.state_for(db, c) == "past_due"
    assert billing.handle_webhook(db, event("subscription.cancelled", sub), "evt_5") == "cancelled"
    assert c.cancelled_at and c.deletion_due - c.cancelled_at == timedelta(days=30)
    assert billing.handle_webhook(db, {"event": "payment.captured", "payload": {}}, "evt_6") == "ignored"


def test_gulf_invoice_and_bank_transfer(db, env):
    env.bank.update(account_name="HRMS Cloud", iban="AE070331234567890123456")
    c = make_client(db, "gulf", country="AE", region=None)
    out = billing.upgrade(db, c, "starter", "yearly")
    assert out["kind"] == "invoice" and out["bank"]["iban"].startswith("AE07")
    inv = out["invoice"]
    assert inv["currency"] == "AED" and inv["subtotal"] == 2490.0 and inv["tax"] == 124.5 and inv["tax_label"] == "VAT"
    row = db.query(Invoice).filter_by(number=inv["number"]).one()
    billing.mark_paid(db, row, "TRX-778")
    assert c.plan == "starter" and c.period == "yearly" and (c.period_end - datetime.utcnow()).days >= 364
    late = c.period_end - timedelta(days=3)                            # the renewal invoice, a week ahead
    renewal = billing.renew_bank_transfer(db, c, late)
    assert renewal and renewal.due_at == c.period_end and billing.renew_bank_transfer(db, c, late) is None


def test_dunning_ladder(db):
    start = datetime(2026, 12, 1)
    c = make_client(db, trial_ends=start, billing_state="trial")
    sent, pushed = [], []
    run = lambda days: billing.run_dunning(db, start + timedelta(days=days, hours=1),  # noqa: E731
                                           send=lambda cl, t: sent.append(t), push=lambda cl: pushed.append(cl.billing_state))
    assert billing.state_for(db, c, start - timedelta(days=1)) == "trial"
    assert run(0) == {"acme": ("trial", "past_due")}
    assert len(sent) == 1 and pushed == ["past_due"]
    run(1)
    assert len(sent) == 1                                              # one reminder per step
    run(3)
    run(6)
    assert len(sent) == 3
    assert run(7)["acme"] == ("past_due", "grace")
    assert run(14)["acme"] == ("grace", "read_only")
    assert run(30)["acme"] == ("read_only", "suspended")
    assert pushed == ["past_due", "grace", "read_only", "suspended"]
    assert db.query(Reminder).count() == 6
    inv = billing.issue_invoice(db, c, "starter", "monthly", "razorpay", at=start + timedelta(days=30))
    billing.mark_paid(db, inv, "pay_9", at=start + timedelta(days=30))
    assert run(30)["acme"] == ("suspended", "active")                 # paid: everything back
    c.operator_hold = True
    assert billing.state_for(db, c) == "suspended"
    c.operator_hold, c.cancelled_at = False, datetime.utcnow()
    assert billing.state_for(db, c) == "cancelled" and billing.plan_for(c)["state"] == "suspended"


def test_plan_payload_for_the_stack(db):
    c = make_client(db, plan="starter", billing_state="read_only")
    p = billing.plan_for(c)
    assert p["max_employees"] == 50 and p["modules"]["hiring"] is False and p["state"] == "read_only"
    assert set(p["modules"]) == set(catalog.MODULES)


def test_no_keys_means_no_online_payment(db, env):
    env.razorpay_key_id = ""
    c = make_client(db)
    with pytest.raises(billing.BillingError) as e:
        billing.upgrade(db, c, "growth", "monthly")
    assert e.value.status == 503 and "not set up" in str(e.value)
    assert not env.razorpay_live
