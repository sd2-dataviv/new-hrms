"""§66 phase 6 (platform hardening): sealed ID numbers and keyed account hashes, audited Show of a full ID, the
audit log's database protection (the SQLite side; tests/pg_hardening_66_6.py checks PostgreSQL), webhook retries
and dead letters, SAML sign-in and SCIM groups, HR scope by department and site.

    pytest tests/test_platform_hardening_66_6.py -v
"""
import base64
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.models  # noqa: F401
from app.core import fieldcrypt
from app.core.dependencies import get_current_user
from app.core.rate_limit import limiter
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeStatutory
from app.models.employee import Employee
from app.models.hr_access_role import HRAccessRole
from app.models.integrations import Webhook, WebhookDelivery
from app.models.org import EmployeeIdDocument, HRScope
from app.models.payee import Payee
from app.models.payout import CompanyBankAccount, PayoutLine
from app.services import key_check, payouts, secretbox, webhooks
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def hr(db, name="Hema", hr_role=None, custom=None):
    e = make_employee(db, name, role="admin")
    if hr_role:
        e.hr_role = hr_role
    if custom is not None:
        r = HRAccessRole(name=f"{name} role", areas={k: "change" for k in ("employees", "payroll", "compliance")},
                         switches=custom)
        db.add(r)
        db.flush()
        e.hr_access_role_id = r.id
    db.commit()
    return e


def client(db, who, *routers):
    api = _api(db, *routers)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def raw(db, table, col, rid):
    return db.execute(text(f"SELECT {col} FROM {table} WHERE id = :i"), {"i": rid}).scalar()


def audits(db, action):
    return db.query(AuditLog).filter(AuditLog.action == action).order_by(AuditLog.id).all()


# ─────────────────────────────────────────────────────────────── A. sealed IDs, keyed hashes

def test_id_numbers_are_sealed_and_exact_matches_still_work(db):
    from app.routers import compliance
    asha, ravi = make_employee(db, "Asha"), make_employee(db, "Ravi")
    st = EmployeeStatutory(employee_id=asha.id, uan="100200300400", pf_number="MH/BAN/123", esic_ip="3100123456",
                           pan="ABCDE1234F", wps_person_id="LC12345", bank_account="123456789012")
    db.add(st)
    p = Payee(name="Acme Labour", pan="AAACA1234Q")
    db.add(p)
    db.add(CompanyBankAccount(entity_id=None, account_number="50200012345678", rzp_account_number="2323230001"))
    db.commit()
    for col in ("uan", "pf_number", "esic_ip", "pan", "wps_person_id", "bank_account"):
        assert raw(db, "employee_statutory", col, st.id).startswith("enc1:"), col
    assert raw(db, "payees", "pan", p.id).startswith("enc1:")
    assert raw(db, "company_bank_accounts", "account_number", 1).startswith("enc1:")
    db.expire_all()
    assert db.get(EmployeeStatutory, st.id).pan == "ABCDE1234F"
    assert db.query(EmployeeStatutory).filter(EmployeeStatutory.uan == "100200300400").one().employee_id == asha.id
    assert db.query(Payee).filter(Payee.pan.in_(["AAACA1234Q"])).count() == 1
    assert key_check.plain_counts(db) == {}
    who = {"u": hr(db)}
    api = client(db, who, compliance.router)
    r = api.put(f"/api/compliance/employees/{ravi.id}/statutory", json={"uan": "1002 0030 0400"})
    assert r.status_code == 409 and "UAN" in r.text                       # the clash found through the seal
    from app.models.tax import TaxDeclaration
    d = TaxDeclaration(employee_id=asha.id, fy="2026-27", rent={"monthly": 20000, "landlord_pan": "ZZZZZ9999Z"})
    db.add(d)
    db.commit()
    assert "landlord_pan" not in str(raw(db, "tax_declarations", "rent", d.id))
    db.expire_all()
    assert db.get(TaxDeclaration, d.id).rent["landlord_pan"] == "ZZZZZ9999Z"


def test_account_hashes_are_keyed_and_follow_a_new_key(db, monkeypatch):
    acct, ifsc = "123456789012", "HDFC0001234"
    plain = hashlib.sha256(f"{acct}|{ifsc}".encode()).hexdigest()
    h = payouts._hash(acct, ifsc)
    assert h and h != plain and h == payouts._hash(acct + " ", ifsc.lower())   # keyed, the same for the same account
    emp = make_employee(db, "Asha")
    st = EmployeeStatutory(employee_id=emp.id, bank_account=acct, bank_ifsc=ifsc, bank_hash=h, rzp_fund_account_id="fa_1")
    other = make_employee(db, "Ravi")
    st2 = EmployeeStatutory(employee_id=other.id, bank_account="999", bank_ifsc=ifsc, bank_hash=h, rzp_fund_account_id="fa_2")
    db.add_all([st, st2])
    db.flush()
    from app.models.payout import PayoutBatch
    b = PayoutBatch(source="month", mode="file", status="draft", created_by=emp.id)
    db.add(b)
    db.flush()
    ln = PayoutLine(batch_id=b.id, employee_id=emp.id, name="Asha", amount=10, account_hash=h)
    db.add(ln)
    db.commit()
    old_key = fieldcrypt.base_keys()[0]
    new_key = secrets.token_bytes(32)
    monkeypatch.setattr(fieldcrypt, "base_keys", lambda: [new_key, old_key])
    assert key_check.rehash_accounts(db) == 3
    db.refresh(st)
    db.refresh(st2)
    db.refresh(ln)
    assert st.bank_hash == ln.account_hash == fieldcrypt.lookup_hash(f"{acct}|{ifsc}", new_key)
    assert st2.bank_hash is None and st2.rzp_fund_account_id is None     # the account changed since: a new fund account


def test_gulf_line_hashes_are_keyed_and_follow_a_new_key(db, monkeypatch):
    from app.models.payout import PayoutBatch
    iban, code, wps = "AE070331234567890123456", "987654321", "12345678901234"
    plain = hashlib.sha256(f"{iban}|{code}|{wps}".encode()).hexdigest()
    h = payouts._ghash(iban, code, wps)
    assert h and h != plain and h == payouts._ghash(iban.lower() + " ", code, wps)    # keyed, as India's
    emp, moved = make_employee(db, "Omar"), make_employee(db, "Sara")
    db.add_all([EmployeeStatutory(employee_id=emp.id, iban=iban, bank_routing_code=code, wps_person_id=wps),
                EmployeeStatutory(employee_id=moved.id, iban="AE460260001015333439101", bank_routing_code=code,
                                  wps_person_id="99")])
    b = PayoutBatch(source="month", mode="file", status="approved", created_by=emp.id, currency="AED")
    db.add(b)
    db.flush()
    ln = PayoutLine(batch_id=b.id, employee_id=emp.id, name="Omar", amount=10, account_hash=h, bank_code=code)
    gone = PayoutLine(batch_id=b.id, employee_id=moved.id, name="Sara", amount=10, account_hash=h, bank_code=code)
    db.add_all([ln, gone])
    db.commit()
    assert not payouts._account_changed(db, ln) and payouts._account_changed(db, gone)
    old_key = fieldcrypt.base_keys()[0]
    new_key = secrets.token_bytes(32)
    monkeypatch.setattr(fieldcrypt, "base_keys", lambda: [new_key, old_key])
    assert payouts._account_changed(db, ln)                              # the new key's fingerprint differs
    assert key_check.rehash_accounts(db) == 1
    db.refresh(ln)
    db.refresh(gone)
    assert ln.account_hash == fieldcrypt.lookup_hash(f"{iban}|{code}|{wps}", new_key)
    assert not payouts._account_changed(db, ln)
    assert gone.account_hash == h and payouts._account_changed(db, gone)   # changed since: kept, still refused


# ─────────────────────────────────────────────────────────────── B. masked by default, audited Show

def test_statutory_ids_are_masked_and_show_is_audited(db):
    from app.routers import compliance
    asha = make_employee(db, "Asha")
    db.add(EmployeeStatutory(employee_id=asha.id, uan="100200300400", pan="ABCDE1234F", bank_account="123456789012",
                             bank_ifsc="HDFC0001234"))
    db.commit()
    full, assistant = hr(db), hr(db, "Anu", hr_role="assistant")
    plain_custom = hr(db, "Cara", custom={"sens_tax": True, "sens_bank": True})
    shower = hr(db, "Dev", custom={"sens_tax": True, "sens_bank": True, "sens_full_ids": True})
    who = {"u": full}
    api = client(db, who, compliance.router)
    v = api.get(f"/api/compliance/employees/{asha.id}/statutory").json()
    assert v["pan"] == "••••234F" and v["uan"] == "••••0400" and v["bank_account"] == "••••9012"
    assert v["bank_ifsc"] == "HDFC0001234" and set(v["can_reveal"]) == {"pan", "uan", "bank_account"}
    r = api.post(f"/api/compliance/employees/{asha.id}/statutory/reveal", json={"fields": ["pan", "uan"]})
    assert r.json() == {"pan": "ABCDE1234F", "uan": "100200300400"}
    a = audits(db, "sensitive_field_viewed")[-1]
    assert a.performed_by == full.id and a.resource_id == str(asha.id) and a.details["fields"] == ["pan", "uan"]
    assert "ABCDE1234F" not in json.dumps(a.details)                        # never the value
    for person in (assistant, plain_custom):
        who["u"] = person
        assert api.get(f"/api/compliance/employees/{asha.id}/statutory").json()["can_reveal"] == []
        r = api.post(f"/api/compliance/employees/{asha.id}/statutory/reveal", json={"fields": ["pan"]})
        assert r.status_code == 403 and r.json()["code"] == "reveal_not_allowed"
    refused = [x for x in audits(db, "sensitive_field_viewed") if x.status == "failure"]
    assert {x.performed_by for x in refused} == {assistant.id, plain_custom.id}
    who["u"] = shower
    assert api.post(f"/api/compliance/employees/{asha.id}/statutory/reveal",
                    json={"fields": ["bank_account"]}).json() == {"bank_account": "123456789012"}
    who["u"] = asha                                                          # the person: their own, not audited
    n = len(audits(db, "sensitive_field_viewed"))
    assert api.post(f"/api/compliance/employees/{asha.id}/statutory/reveal", json={"fields": ["pan"]}).json() == \
        {"pan": "ABCDE1234F"} and len(audits(db, "sensitive_field_viewed")) == n
    who["u"] = full                                                          # a masked value sent back = unchanged
    r = api.put(f"/api/compliance/employees/{asha.id}/statutory", json={"pan": "••••234F", "pf_number": "••••1234",
                                                                        "esic_ip": "3100123456"})
    assert r.status_code == 200, r.text
    st = db.query(EmployeeStatutory).filter_by(employee_id=asha.id).one()
    db.refresh(st)
    assert st.pan == "ABCDE1234F" and st.pf_number is None and st.esic_ip == "3100123456"


def test_document_number_company_account_and_payee_pan_show(db):
    from app.routers import org, payees, payouts as payout_routes, vault
    asha = make_employee(db, "Asha")
    d = EmployeeIdDocument(employee_id=asha.id, kind="passport", number="Z1234567")
    db.add(d)
    db.add(CompanyBankAccount(entity_id=None, account_number="50200012345678"))
    p = Payee(name="Acme Labour", pan="AAACA1234Q")
    db.add(p)
    db.commit()
    who = {"u": hr(db)}
    api = client(db, who, org.router, vault.router, payout_routes.router, payees.router)
    docs = api.get(f"/api/org/employees/{asha.id}/documents").json()
    assert docs[0]["number"] == "••••4567" and docs[0]["can_reveal"] is True
    assert api.post(f"/api/vault/documents/{d.id}/reveal").json() == {"id_number": "Z1234567"}
    r = api.put(f"/api/org/documents/{d.id}", json={"kind": "passport", "number": "••••4567", "notes": "Renewed"})
    assert r.status_code == 200, r.text
    db.refresh(d)
    assert d.number == "Z1234567" and d.notes == "Renewed"                 # masked number kept
    acct = api.get("/api/payouts/accounts").json()
    assert acct["account_number"] == "••••5678" and acct["can_reveal"] is True
    assert api.post("/api/payouts/accounts/reveal").json() == {"account_number": "50200012345678"}
    listed = api.get("/api/payees").json()
    assert listed[0]["pan"] == "••••234Q" and listed[0]["can_reveal"] is True
    assert api.post(f"/api/payees/{p.id}/reveal").json() == {"pan": "AAACA1234Q"}
    r = api.put(f"/api/payees/{p.id}", json={"name": "Acme Labour", "pan": "••••234Q"})
    assert r.status_code == 200, r.text
    db.refresh(p)
    assert p.pan == "AAACA1234Q"
    screens = {a.details["screen"] for a in audits(db, "sensitive_field_viewed")}
    assert screens == {"vault:passport", "company_bank_account", "payee"}
    who["u"] = asha                                                          # the person sees their own number
    assert api.get(f"/api/org/employees/{asha.id}/documents").json()[0]["number"] == "Z1234567"


def test_report_id_columns_are_masked_on_screen_and_for_downloads_without_show(db):
    from app.services import report_builder as rb
    definition = {"dataset": "statutory", "fields": ["employee_name", "pan"]}
    try:
        rb.validate(definition)
    except Exception:  # noqa: BLE001  (the dataset's own field names)
        definition = {"dataset": "statutory", "fields": ["pan"]}
    cols = [rb.Column(k, k, "text") for k in definition["fields"]]
    row = ["Asha", "ABCDE1234F"][-len(cols):]
    res = rb.Result("statutory", cols, [list(row)], 1, 100, False, [], False)
    assert rb.mask_ids_on_screen(res, definition) == ["pan"] and res.rows[0][-1] == "••••234F"
    full, assistant = hr(db), hr(db, "Anu", hr_role="payroll")
    custom = hr(db, "Cara", custom={"sens_tax": True})
    for who, hidden in ((full, []), (assistant, []), (custom, ["pan"])):
        res = rb.Result("statutory", cols, [list(row)], 1, 100, False, [], False)
        assert rb.mask_ids_on_screen(res, definition, db, who) == hidden
        assert (res.rows[0][-1] == "ABCDE1234F") == (not hidden)


# ─────────────────────────────────────────────────────────────── C. the audit log (the SQLite side)

def test_audit_trim_floor_and_checks(db):
    from app.db_roles import audit_protection, runtime_url
    from app.services import audit_service, controls, retention
    assert retention.save_settings(db, None, {"audit_log_years": 7})["audit_log_years"] == 7
    with pytest.raises(Exception):
        retention.save_settings(db, None, {"audit_log_years": 3})          # the database refuses shorter
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, retention.SETTINGS_KEY)
    row.value = json.dumps({**json.loads(row.value), "audit_log_years": 2})   # an old saved value
    db.commit()
    assert retention.settings_of(db)["audit_log_years"] == 7
    old = datetime.utcnow() - timedelta(days=8 * 366)
    keep = make_employee(db, "Held")
    db.add_all([AuditLog(action="a", timestamp=old, resource_type="employee", resource_id=str(keep.id)),
                AuditLog(action="b", timestamp=old, resource_type=None),
                AuditLog(action="c", timestamp=datetime.utcnow())])
    db.commit()
    assert audit_service.trim_audit(db, datetime.utcnow() - timedelta(days=7 * 366), [str(keep.id)]) == 1
    assert sorted(a.action for a in db.query(AuditLog).filter(AuditLog.action.in_(["a", "b", "c"]))) == ["a", "c"]
    assert audit_protection(db)["status"] == "na"
    url = runtime_url("postgresql://hr_user:own%40er@db:5432/hr_manager", "p@ss/word")
    assert url == "postgresql://hrms_runtime:p%40ss%2Fword@db:5432/hr_manager"
    keys = {r["key"]: r for r in controls.run_checks(db)}
    assert keys["audit_append_only"]["status"] == "na" and keys["ids_sealed"]["status"] == "pass"
    assert keys["pitr"]["status"] == "na" and keys["pitr_drill"]["status"] == "na"


# ─────────────────────────────────────────────────────────────── E. webhooks: durable retries, dead letters

class _Client(httpx.Client):
    def send(self, request, **kw):
        return self._transport.handle_request(request)


@pytest.fixture
def receiver(db, monkeypatch):
    from app.core import database
    from sqlalchemy.orm import Session
    state = SimpleNamespace(answers=[], seen=[])

    def handler(request):
        state.seen.append(request)
        a = state.answers.pop(0) if state.answers else 200
        return httpx.Response(a)
    monkeypatch.setattr(webhooks, "client_factory", lambda: _Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(database, "SessionLocal", lambda: Session(bind=db.get_bind()))
    monkeypatch.setattr(webhooks.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(webhooks, "RETRY_DELAYS", (0, 0, 0))
    monkeypatch.setattr(webhooks, "_pool", SimpleNamespace(submit=lambda fn, *a: fn(*a),
                                                           map=lambda fn, ids: [fn(i) for i in ids]))
    hook = Webhook(name="ERP", url="https://erp.example.test/hook", events=["punch.created"],
                   secret_enc=secretbox.seal("whsec_test"))
    db.add(hook)
    db.commit()
    state.hook = hook
    return state


def _delivery(db, i):
    d = db.get(WebhookDelivery, i)
    db.refresh(d)
    return d


def test_a_failing_receiver_is_retried_then_dead_lettered_and_replayed(db, receiver, monkeypatch):
    receiver.answers = [500, 500, 500]
    webhooks.emit(db, "punch.created", {"employee_id": 7})
    d = db.query(WebhookDelivery).one()
    d = _delivery(db, d.id)
    assert (d.state, d.attempts, d.ok) == ("queued", 3, False)
    assert 50 <= (d.next_try_at - datetime.utcnow()).total_seconds() <= 61         # then 1 minute
    assert webhooks.retry_due() == 0                                                  # not due yet
    monkeypatch.setattr(webhooks, "RETRY_SCHEDULE", (0, 0))
    d.next_try_at = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    receiver.answers = [503, 503]
    assert webhooks.retry_due() == 1 and _delivery(db, d.id).state == "queued"
    _delivery(db, d.id).next_try_at = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    assert webhooks.retry_due() == 1
    d = _delivery(db, d.id)
    assert (d.state, d.attempts) == ("dead", 5) and d.dead_at is not None
    assert audits(db, "webhook_dead") and webhooks.dead_count(db) == 1
    receiver.answers = [200]
    me = hr(db)
    new = webhooks.replay(db, d, me)
    assert _delivery(db, new.id).state == "delivered" and _delivery(db, d.id).state == "replayed"
    assert json.loads(receiver.seen[-1].content)["id"] == d.id                  # the receiver can drop a duplicate
    assert new.replay_of == d.id and webhooks.dead_count(db) == 0
    with pytest.raises(Exception):
        webhooks.replay(db, _delivery(db, d.id), me)                            # only a dead letter


def test_refused_stuck_discard_and_the_api(db, receiver):
    from app.routers import integrations
    receiver.answers = [400]
    webhooks.emit(db, "punch.created", {"employee_id": 1})
    d = db.query(WebhookDelivery).order_by(WebhookDelivery.id.desc()).first()
    d = _delivery(db, d.id)
    assert (d.state, d.attempts) == ("dead", 1)                                 # refused: no more tries
    stuck = WebhookDelivery(webhook_id=receiver.hook.id, event="punch.created", payload={}, state="sending",
                            attempts=3, next_try_at=datetime.utcnow() - timedelta(minutes=1))
    db.add(stuck)
    db.commit()
    receiver.answers = [200]
    assert webhooks.retry_due() == 1 and _delivery(db, stuck.id).state == "delivered"   # cut off by a restart
    who = {"u": hr(db)}
    api = client(db, who, integrations.router)
    dl = api.get("/api/integrations/webhooks/dead-letters").json()
    assert dl["total"] == 1 and dl["rows"][0]["id"] == d.id and dl["rows"][0]["webhook"] == "ERP"
    assert api.get("/api/integrations/webhooks").json()[0]["dead_letters"] == 1
    assert api.post(f"/api/integrations/webhooks/deliveries/{d.id}/discard", json={"reason": ""}).status_code == 422
    r = api.post(f"/api/integrations/webhooks/deliveries/{d.id}/discard", json={"reason": "ERP replaced"})
    assert r.json()["state"] == "discarded" and audits(db, "webhook_discarded")
    assert api.post(f"/api/integrations/webhooks/deliveries/{d.id}/replay").status_code == 409
    scoped = hr(db, "Sana")
    from app.models.org import LegalEntity
    ent = LegalEntity(name="ABC", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, is_default=True)
    db.add(ent)
    db.flush()
    db.add(HRScope(employee_id=scoped.id, entity_id=ent.id))
    db.commit()
    who["u"] = scoped
    assert api.get("/api/integrations/webhooks/dead-letters").status_code == 403    # Group HR only


# ─────────────────────────────────────────────────────────────── F. SAML sign-in

REDIRECT = "https://hr.example.test/sso/callback"
IDP = "https://idp.example.test/saml"


def _cert(cn="Test IdP"):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.utcnow()
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=365)).sign(key, hashes.SHA256()))
    return (key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                              serialization.NoEncryption()).decode(),
            cert.public_bytes(serialization.Encoding.PEM).decode())


@pytest.fixture(scope="module")
def idp_keys():
    return {"good": _cert(), "other": _cert("Someone Else")}


def _response(st, provider_id, email="ravi@acme.test", sign="assertion", keys=None, audience=None, dest=None,
              minutes=5, in_response_to=None, assertion_id=None, doctype=""):
    from onelogin.saml2.utils import OneLogin_Saml2_Utils
    fmt = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    now = datetime.utcnow()
    acs = f"https://hr.example.test/api/sso/saml/{provider_id}/acs"
    sp = f"https://hr.example.test/api/sso/saml/{provider_id}/metadata"
    irt = in_response_to or st.nonce
    aid = assertion_id or "_" + secrets.token_hex(16)
    assertion = (
        f'<saml:Assertion xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="{aid}" Version="2.0" '
        f'IssueInstant="{fmt(now)}"><saml:Issuer>{IDP}</saml:Issuer><saml:Subject>'
        f'<saml:NameID Format="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress">{email}</saml:NameID>'
        f'<saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer"><saml:SubjectConfirmationData '
        f'NotOnOrAfter="{fmt(now + timedelta(minutes=minutes))}" Recipient="{acs}" InResponseTo="{irt}"/>'
        f'</saml:SubjectConfirmation></saml:Subject><saml:Conditions NotBefore="{fmt(now - timedelta(minutes=1))}" '
        f'NotOnOrAfter="{fmt(now + timedelta(minutes=minutes))}"><saml:AudienceRestriction><saml:Audience>'
        f'{audience or sp}</saml:Audience></saml:AudienceRestriction></saml:Conditions>'
        f'<saml:AuthnStatement AuthnInstant="{fmt(now)}" SessionIndex="{aid}"><saml:AuthnContext>'
        f'<saml:AuthnContextClassRef>urn:oasis:names:tc:SAML:2.0:ac:classes:PasswordProtectedTransport'
        f'</saml:AuthnContextClassRef></saml:AuthnContext></saml:AuthnStatement></saml:Assertion>')
    key, cert = keys
    if sign == "assertion":
        assertion = OneLogin_Saml2_Utils.add_sign(assertion, key, cert)
        assertion = assertion.decode() if isinstance(assertion, bytes) else assertion
    resp = (f'{doctype}<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            f'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_{secrets.token_hex(16)}" Version="2.0" '
            f'IssueInstant="{fmt(now)}" Destination="{dest or acs}" InResponseTo="{irt}">'
            f'<saml:Issuer>{IDP}</saml:Issuer><samlp:Status><samlp:StatusCode '
            f'Value="urn:oasis:names:tc:SAML:2.0:status:Success"/></samlp:Status>{assertion}</samlp:Response>')
    if sign == "response":
        resp = OneLogin_Saml2_Utils.add_sign(resp, key, cert)
        resp = resp.decode() if isinstance(resp, bytes) else resp
    return base64.b64encode(resp.encode() if isinstance(resp, str) else resp).decode()


@pytest.fixture
def saml(db, idp_keys, monkeypatch):
    from app.models.sso import SsoProvider
    from app.routers import sso as sso_routes
    monkeypatch.setattr(limiter, "enabled", False)
    p = SsoProvider(name="Acme ADFS", kind="generic", protocol="saml", saml_entity_id=IDP,
                    saml_sso_url="https://idp.example.test/saml/sso",
                    saml_certs=[idp_keys["good"][1].replace("-----BEGIN CERTIFICATE-----", "")
                                .replace("-----END CERTIFICATE-----", "").replace("\n", "")],
                    allowed_domains=["acme.test"], is_active=True)
    db.add(p)
    db.commit()
    who = {"u": None}
    api = client(db, who, sso_routes.router)
    api.who = who
    return SimpleNamespace(p=p, api=api, keys=idp_keys)


def _start(db, s):
    from app.models.sso import SsoLoginState
    r = s.api.get(f"/api/sso/{s.p.id}/start", params={"next": "/leaves", "redirect_uri": REDIRECT})
    assert r.status_code == 200, r.text
    url = r.json()["authorize_url"]
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://idp.example.test/saml/sso?") and "SAMLRequest" in q
    return db.query(SsoLoginState).filter_by(state=q["RelayState"][0]).one()


def _acs(s, st, saml_response):
    return s.api.post(f"/api/sso/saml/{s.p.id}/acs", data={"SAMLResponse": saml_response, "RelayState": st.state},
                      follow_redirects=False)


def test_saml_signs_in_through_the_spa_callback(db, saml):
    ravi = make_employee(db, "Ravi")
    ravi.email = "ravi@acme.test"
    db.commit()
    md = saml.api.get(f"/api/sso/saml/{saml.p.id}/metadata")
    assert md.status_code == 200 and b"AssertionConsumerService" in md.content
    for sign in ("assertion", "response"):
        st = _start(db, saml)
        r = _acs(saml, st, _response(st, saml.p.id, sign=sign, keys=saml.keys["good"]))
        assert r.status_code == 303, r.text
        q = parse_qs(urlparse(r.headers["location"]).query)
        assert r.headers["location"].startswith(REDIRECT) and q["state"] == [st.state]
        body = saml.api.post("/api/sso/callback", json={"code": q["code"][0], "state": st.state}).json()
        assert body["employee_id"] == ravi.id and body["access_token"] and body["next"] == "/leaves"
        again = saml.api.post("/api/sso/callback", json={"code": q["code"][0], "state": st.state})
        assert again.status_code == 400                                      # the code works once


@pytest.mark.parametrize("case,reason", [
    ("unsigned", "bad_signature"), ("other_key", "bad_signature"), ("audience", "wrong_audience"),
    ("destination", "wrong_destination"), ("expired", "expired"), ("request", "wrong_request"),
    ("doctype", None), ("unknown_email", "unknown_email")])
def test_saml_answers_that_are_refused(db, saml, case, reason):
    ravi = make_employee(db, "Ravi")
    ravi.email = "ravi@acme.test"
    db.commit()
    st = _start(db, saml)
    kw = {"keys": saml.keys["good"]}
    if case == "unsigned":
        kw["sign"] = None
    elif case == "other_key":
        kw["keys"] = saml.keys["other"]
    elif case == "audience":
        kw["audience"] = "https://someone-else.test/sp"
    elif case == "destination":
        kw["dest"] = "https://evil.test/acs"
    elif case == "expired":
        kw["minutes"] = -10
    elif case == "request":
        kw["in_response_to"] = "ONELOGIN_not_this_request"
    elif case == "doctype":
        kw["doctype"] = '<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
    elif case == "unknown_email":
        kw["email"] = "nobody@acme.test"
    r = _acs(saml, st, _response(st, saml.p.id, **kw))
    if case == "unknown_email":                                              # checked, then refused at the callback
        q = parse_qs(urlparse(r.headers["location"]).query)
        res = saml.api.post("/api/sso/callback", json={"code": q["code"][0], "state": st.state})
        assert res.status_code == 403 and res.json()["code"] == "sso_unknown_email"
        return
    assert r.status_code == 303 and "error=sso_" in r.headers["location"] and "code=" not in r.headers["location"]
    fails = [a for a in audits(db, "sso_login_failed") if (a.details or {}).get("step") == "saml_acs"]
    assert fails and (reason is None or fails[-1].details["reason"] == reason), fails[-1].details


def test_saml_assertion_replay_and_the_admin_api(db, saml):
    ravi = make_employee(db, "Ravi")
    ravi.email = "ravi@acme.test"
    db.commit()
    st = _start(db, saml)
    answer = _response(st, saml.p.id, keys=saml.keys["good"], assertion_id="_same-assertion")
    assert _acs(saml, st, answer).status_code == 303
    st2 = _start(db, saml)
    replay = _response(st2, saml.p.id, keys=saml.keys["good"], assertion_id="_same-assertion")
    r = _acs(saml, st2, replay)
    assert "error=sso_replayed" in r.headers["location"]
    saml.api.who["u"] = hr(db)
    listed = saml.api.get("/api/sso/admin/providers").json()["providers"][0]
    assert listed["protocol"] == "saml" and listed["saml_certs"][0]["fingerprint"]
    assert listed["sp_acs_url"].endswith(f"/api/sso/saml/{saml.p.id}/acs")
    bad = saml.api.post("/api/sso/admin/providers", json={"name": "Half", "protocol": "saml"})
    assert bad.status_code == 422
    cert = saml.keys["other"][1]
    meta = (f'<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" entityID="https://idp2.test/x">'
            f'<md:IDPSSODescriptor protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">'
            f'<md:KeyDescriptor use="signing"><ds:KeyInfo xmlns:ds="http://www.w3.org/2000/09/xmldsig#"><ds:X509Data>'
            f'<ds:X509Certificate>{"".join(l for l in cert.splitlines() if "-----" not in l)}</ds:X509Certificate>'
            f'</ds:X509Data></ds:KeyInfo></md:KeyDescriptor><md:SingleSignOnService '
            f'Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect" Location="https://idp2.test/sso"/>'
            f'</md:IDPSSODescriptor></md:EntityDescriptor>')
    ok = saml.api.post("/api/sso/admin/providers", json={"name": "Idp Two", "protocol": "saml", "saml_metadata_xml": meta})
    assert ok.status_code == 201, ok.text
    assert ok.json()["saml_entity_id"] == "https://idp2.test/x" and ok.json()["saml_sso_url"] == "https://idp2.test/sso"


# ─────────────────────────────────────────────────────────────── F. SCIM groups -> HR roles

@pytest.fixture
def scim(db):
    from app.models.integrations import ApiKey
    from app.routers import scim as scim_routes
    raw_key = f"hrms_{secrets.token_hex(4)}_{secrets.token_hex(16)}"
    k = ApiKey(name="Entra", prefix="_".join(raw_key.split("_")[:2]),
               key_hash=hashlib.sha256(raw_key.encode()).hexdigest(), scopes=["scim"])
    db.add(k)
    db.commit()
    who = {"u": None}
    api = client(db, who, scim_routes.router)
    return SimpleNamespace(api=api, h={"Authorization": f"Bearer {raw_key}"})


def test_scim_groups_give_and_take_hr_roles(db, scim):
    from app.models.location import Location
    from app.models.org import LegalEntity
    from app.models.sso import ScimGroup
    from app.services import scim_groups
    group_hr = hr(db, "Grace")
    manual = hr(db, "Mona", hr_role="payroll")                    # HR made in the HRMS
    ravi, sita = make_employee(db, "Ravi"), make_employee(db, "Sita")
    ent = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, is_default=True)
    db.add(ent)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = ent.id
    db.commit()
    r = scim.api.post("/api/scim/v2/Groups", headers=scim.h, json={
        "schemas": [scim_groups.GROUP], "displayName": "HR Payroll", "externalId": "g-1",
        "members": [{"value": str(ravi.id)}, {"value": str(manual.id)}]})
    assert r.status_code == 201, r.text
    gid = int(r.json()["id"])
    g = db.get(ScimGroup, gid)
    with pytest.raises(Exception) as e:                            # full HR needs a scope: never full Group HR
        scim_groups.save_role(db, group_hr, g, {"hr_role": "full", "scopes": []})
    assert "scope" in str(e.value.detail)
    out = scim_groups.save_role(db, group_hr, g, {"hr_role": "payroll", "scopes": [{"entity_id": ent.id}]})
    db.refresh(ravi)
    db.refresh(manual)
    assert out["results"] == {ravi.id: "given", manual.id: "kept"}
    assert (ravi.role, ravi.hr_role, ravi.role_source) == ("admin", "payroll", "scim")
    assert manual.role_source == "manual" and manual.hr_role == "payroll"
    assert db.query(HRScope).filter_by(employee_id=ravi.id).count() == 1
    r = scim.api.patch(f"/api/scim/v2/Groups/{gid}", headers=scim.h, json={
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": [{"op": "Add", "path": "members", "value": [{"value": str(sita.id)}]},
                       {"op": "Remove", "path": f'members[value eq "{ravi.id}"]'}]})
    assert r.status_code == 200, r.text
    db.refresh(ravi)
    db.refresh(sita)
    assert (ravi.role, ravi.role_source, ravi.hr_role) == ("employee", "manual", None)
    assert db.query(HRScope).filter_by(employee_id=ravi.id).count() == 0 and sita.role == "admin"
    changes = [a.details["result"] for a in audits(db, "scim_role_changed")]
    assert sorted(changes) == ["given", "given", "removed"]
    listed = scim.api.get("/api/scim/v2/Groups", headers=scim.h, params={"filter": 'displayName eq "HR Payroll"'}).json()
    assert listed["totalResults"] == 1 and {m["value"] for m in listed["Resources"][0]["members"]} == \
        {str(manual.id), str(sita.id)}
    r = scim.api.patch(f"/api/scim/v2/Users/{sita.id}", headers=scim.h, json={
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": [{"op": "replace", "path": "title", "value": "Payroll Lead"}]})
    assert r.status_code == 200                                     # HR a group gave: the provider may update
    r = scim.api.patch(f"/api/scim/v2/Users/{manual.id}", headers=scim.h, json={
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": [{"op": "replace", "path": "title", "value": "x"}]})
    assert r.status_code == 403                                     # Stage 3: HR made in the HRMS stays the HRMS's
    assert scim.api.delete(f"/api/scim/v2/Groups/{gid}", headers=scim.h).status_code == 204
    db.refresh(sita)
    assert sita.role == "employee"


# ─────────────────────────────────────────────────────────────── G. HR scope by department and site

from test_org_scope import org  # noqa: E402,F401  (fixture: two entities, a site each, a division)


def _scoped(o, rows):
    from app.models.department import Department
    db = o.db
    prod = Department(name="Production")
    qual = Department(name="Quality")
    db.add_all([prod, qual])
    db.flush()
    from app.models.location import Location
    nashik = Location(name="Nashik plant", timezone="Asia/Kolkata", entity_id=o.india.id)
    db.add(nashik)
    db.flush()
    o.raj.department_id = prod.id
    o.nosite.department_id = qual.id
    worker = Employee(name="Kiran", email="kiran@x.test", hashed_password="x", role="employee", location_id=nashik.id,
                      department_id=prod.id)
    head = Employee(name="Site Hr", email="sitehr@x.test", hashed_password="x", role="admin")
    db.add_all([worker, head])
    db.flush()
    for r in rows(SimpleNamespace(prod=prod, qual=qual, nashik=nashik, **{k: getattr(o, k) for k in
                                                                         ("india", "uae", "pune", "dubai", "packing")})):
        db.add(HRScope(employee_id=head.id, **r))
    db.commit()
    return head, worker, SimpleNamespace(prod=prod, qual=qual, nashik=nashik)


def _names(db):
    return sorted(e.name for e in db.query(Employee).all())


def test_a_site_row_sees_only_that_site(org):
    from app.services import org_scope
    head, kiran, x = _scoped(org, lambda r: [{"entity_id": r.india.id, "location_id": r.nashik.id}])
    scope = org_scope.apply(org.db, head)
    assert _names(org.db) == ["Kiran", "Site Hr"] and scope.location_ids == {x.nashik.id}
    from app.models.attendance import AttendanceLog
    from app.models.payroll import PayrollRecord
    assert org.db.query(AttendanceLog).count() == 0 and org.db.query(PayrollRecord).count() == 0   # others' rows
    assert scope.label == "ABC India · Nashik plant" and not scope.default_in
    with pytest.raises(Exception) as e:                     # a new employee at another site is refused
        org.db.add(Employee(name="New", email="new@x.test", hashed_password="x", location_id=org.pune.id))
        org.db.flush()
    assert e.value.status_code == 403
    org.db.rollback()
    assert org_scope.hr_covering(org.db, kiran) and head.id in org_scope.hr_covering(org.db, kiran)
    assert head.id not in org_scope.hr_covering(org.db, org.raj)


def test_department_rows_and_rows_together(org):
    from app.services import org_scope
    head, kiran, x = _scoped(org, lambda r: [{"entity_id": r.india.id, "department_id": r.prod.id}])
    org_scope.apply(org.db, head)
    assert _names(org.db) == ["Kiran", "Raj", "Site Hr"]           # Production at both Indian sites
    from app.models.attendance import AttendanceLog
    from app.models.payroll import PayrollRecord
    assert {a.employee_id for a in org.db.query(AttendanceLog)} == {org.raj.id}
    assert {r.employee_id for r in org.db.query(PayrollRecord)} == {org.raj.id}
    org.db.info.pop(org_scope.SCOPE_KEY, None)
    org.db.query(HRScope).filter_by(employee_id=head.id).delete()
    org.db.add(HRScope(employee_id=head.id, entity_id=org.india.id, department_id=x.prod.id, location_id=org.pune.id))
    org.db.add(HRScope(employee_id=head.id, entity_id=org.uae.id, division_id=org.packing.id))   # a division, as before
    org.db.commit()
    scope = org_scope.apply(org.db, head)
    assert _names(org.db) == ["Omar", "Raj", "Site Hr"]
    assert scope.label == "ABC FZE · Packaging, ABC India · Pune plant · Production"
    org.db.info.pop(org_scope.SCOPE_KEY, None)
    org.db.query(HRScope).filter_by(employee_id=head.id).delete()  # the default site's row takes staff with no site
    org.db.add(HRScope(employee_id=head.id, entity_id=org.india.id, location_id=org.pune.id))
    org.db.commit()
    org_scope.apply(org.db, head)
    assert _names(org.db) == ["Group", "Nosite", "Raj", "Site Hr"]


def test_hr_access_api_checks_department_and_site(org):
    from app.routers import org as org_routes
    from app.services import org_scope
    head, _kiran, x = _scoped(org, lambda r: [])
    who = {"u": org.group}
    api = client(org.db, who, org_routes.router)
    bad = api.put(f"/api/org/hr-access/{head.id}", json={"scopes": [{"entity_id": org.uae.id, "location_id": x.nashik.id}]})
    assert bad.status_code == 400 and "site" in bad.json()["detail"]
    r = api.put(f"/api/org/hr-access/{head.id}", json={"scopes": [
        {"entity_id": org.india.id, "location_id": x.nashik.id, "department_id": x.prod.id}]})
    assert r.status_code == 200, r.text
    row = r.json()["scopes"][0]
    assert row["label"] == "ABC India · Nashik plant · Production" and row["department"] == "Production"
    a = audits(org.db, "hr_access_changed")[-1]
    assert a.details["scopes"][0]["location_id"] == x.nashik.id
    org.db.info.pop(org_scope.SCOPE_KEY, None)
    assert org_scope.compute(org.db, head).employee_ids == {head.id, _kiran.id}
