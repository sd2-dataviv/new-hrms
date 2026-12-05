"""The control plane's HTTP API: sign-up with the two codes, the operator's sign-in, the client's signed Billing
calls, the Razorpay webhook, the typed delete confirmation."""
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from cp import auth, signing, stacks
from cp.db import Client, Invoice
from conftest import make_client


@pytest.fixture
def app(env, monkeypatch):
    from cp import main
    started = []
    monkeypatch.setattr(main, "run_job", lambda kind, slug, fn, *a: started.append((kind, slug)) or "job1")
    env.operator_password_hash = auth.hash_password("correct horse battery", n=2**10)
    auth._fails.clear()
    with TestClient(main.app) as client:
        client.started = started
        yield client


def codes(text, email, phone):
    e = re.findall(rf"email to {re.escape(email)}: .*?: (\d{{6}}) is your code", text)[-1]
    p = re.findall(rf"SMS code for {re.escape(phone)}: (\d{{6}})", text)[-1]
    return e, p


def test_signup_with_email_and_phone_codes(app, caplog):
    caplog.set_level("INFO")
    form = {"company": "Gulf Steel LLC", "country": "AE", "admin_name": "Sara", "email": "sara@gulfsteel.example.com",
            "phone": "+971501234567", "plan": "growth", "period": "monthly"}
    assert app.post("/api/signup/start", json={**form, "phone": "0501234567"}).status_code == 422
    r = app.post("/api/signup/start", json=form)
    assert r.status_code == 200, r.text
    sid = r.json()["signup"]
    assert app.post(f"/api/signup/{sid}/resend").status_code == 429           # a minute between codes
    e, p = codes(caplog.text, form["email"], form["phone"])
    bad = app.post(f"/api/signup/{sid}/verify", json={"email_code": e, "phone_code": "000000" if p != "000000" else "111111"})
    assert bad.status_code == 422
    ok = app.post(f"/api/signup/{sid}/verify", json={"email_code": e, "phone_code": p})
    assert ok.status_code == 200 and ok.json()["client"] == "gulf-steel-llc"
    assert app.started == [("provision", "gulf-steel-llc")]
    st = app.get(f"/api/signup/{sid}/status").json()
    assert st["status"] == "pending"
    assert app.post(f"/api/signup/{sid}/verify", json={"email_code": e, "phone_code": p}).status_code == 404
    again = app.post("/api/signup/start", json=form)
    assert again.status_code == 409                                             # one account per email


def login(app):
    return app.post("/api/op/login", json={"email": "ops@example.com", "password": "correct horse battery"})


def test_operator_sign_in_lock_and_header(app):
    assert app.get("/api/op/clients").status_code == 401
    for _ in range(5):
        assert app.post("/api/op/login", json={"email": "ops@example.com", "password": "nope"}).status_code == 401
    assert login(app).status_code == 423                                         # locked after 5
    auth._fails.clear()
    assert login(app).status_code == 200
    assert app.get("/api/op/clients").status_code == 200
    assert app.post("/api/op/dunning").status_code == 403                         # no X-CP header
    assert app.post("/api/op/dunning", headers={"X-CP": "1"}).status_code == 200


def test_delete_needs_the_typed_confirmation(app):
    from cp import db as cpdb
    s = cpdb.SessionLocal()
    make_client(s, port=5301, cancelled_at=datetime.utcnow() - timedelta(days=31),
                deletion_due=datetime.utcnow() - timedelta(days=1))
    login(app)
    h = {"X-CP": "1"}
    r = app.post("/api/op/clients/acme/delete", json={"confirm": "delete"}, headers=h)
    assert r.status_code == 409 and 'Type "delete acme"' in r.json()["detail"]
    r = app.post("/api/op/clients/acme/delete", json={"confirm": "delete acme"}, headers=h)
    assert r.status_code == 200 and app.started[-1] == ("delete", "acme")
    s.close()


def test_client_billing_is_signed(app, env):
    from cp import db as cpdb
    s = cpdb.SessionLocal()
    c = make_client(s, port=5301)
    stacks.store_keys(s, c)
    secret = stacks.keys(s, c)["CLOUD_SECRET"]
    path = "/api/client/acme/billing"
    assert app.get(path).status_code == 401
    assert app.get(path, headers=signing.headers("wrong", "GET", path, b"")).status_code == 401
    r = app.get(path, headers=signing.headers(secret, "GET", path, b""))
    assert r.status_code == 200 and r.json()["plan"]["code"] == "trial" and r.json()["plans"][0]["currency"] == "INR"
    up = "/api/client/acme/upgrade"
    body = json.dumps({"plan": "nope", "period": "monthly"}).encode()
    assert app.post(up, content=body, headers=signing.headers(secret, "POST", up, body)).status_code == 422
    other = make_client(s, "other", port=5302)
    stacks.store_keys(s, other)
    other_path = "/api/client/other/billing"                                     # one client's key, another's data
    assert app.get(other_path, headers=signing.headers(secret, "GET", other_path, b"")).status_code == 401
    s.close()


def test_webhook_endpoint(app):
    from cp import db as cpdb
    s = cpdb.SessionLocal()
    make_client(s, port=5301, pending_subscription_id="sub_X", pending_plan="starter")
    body = json.dumps({"event": "subscription.charged", "payload": {
        "subscription": {"entity": {"id": "sub_X", "notes": {"client": "acme", "plan": "starter"}}},
        "payment": {"entity": {"id": "pay_X", "amount": 589882}}}}).encode()
    sig = hmac.new(b"whsec-test", body, hashlib.sha256).hexdigest()
    assert app.post("/api/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": "00"}).status_code == 400
    r = app.post("/api/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "e1"})
    assert r.status_code == 200 and r.json()["result"] == "ok"
    r = app.post("/api/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "e1"})
    assert r.json()["result"] == "duplicate"
    s.expire_all()
    assert s.query(Invoice).filter_by(status="paid").count() == 1
    assert s.query(Client).filter_by(slug="acme").one().plan == "starter"
    s.close()


def test_public_status_has_no_names(app):
    from cp import db as cpdb
    s = cpdb.SessionLocal()
    make_client(s, port=5301, company="Secret Client Ltd")
    s.close()
    r = app.get("/api/status")
    assert r.status_code == 200 and "Secret" not in r.text and r.json()["stacks"] == 1
    assert "Start your HRMS" in app.get("/").text and app.get("/console").status_code == 200
