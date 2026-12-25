"""Phase 17 B: OIDC single sign-on against a fake identity provider built in the test (an RSA / EC key
made here, discovery + JWKS + token served through httpx.MockTransport): nothing reaches a real one.

Covers: discovery and JWKS cached; a valid ID token signs in (the same session as /auth/login);
a bad signature, a wrong audience, an expired token, a wrong nonce and a replayed state are refused;
the email matched case-insensitively; a domain not allowed; an inactive person; the SCIM block;
password_login_blocked with the break-glass HR account; the HR settings API never shows the secret;
"Test" reports what it found, or the error.

    pytest tests/test_sso.py -v
"""
import time
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
import jwt
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

import app.models.sso  # noqa: F401  (the tables, before the db fixture's create_all)
from app.core.rate_limit import limiter
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.refresh_token import RefreshToken
from app.models.sso import ScimLink, SsoIdentity, SsoLoginState, SsoProvider
from app.services import secretbox
from app.services import sso as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

ISSUER = "https://idp.example.test/tenant-1/v2.0"
CLIENT = "hrms-client-id"
SECRET = "s3cret-value-never-shown"
REDIRECT = "https://hr.example.test/sso/callback"


def _pem(key) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


class FakeIdP:
    """Discovery, JWKS and the token endpoint of an identity provider, in memory."""

    def __init__(self, alg="RS256"):
        self.alg = alg
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048) if alg == "RS256" \
            else ec.generate_private_key(ec.SECP256R1())
        self.kid = "key-1"
        algo = RSAAlgorithm if alg.startswith("RS") else ECAlgorithm
        self.jwk = {**algo.to_jwk(self.key.public_key(), as_dict=True), "alg": alg, "kid": self.kid, "use": "sig"}
        self.hits = {"discovery": 0, "jwks": 0, "token": 0}
        self.id_token = None
        self.token_requests = []
        self.down = False

    def mint(self, nonce, sub="idp-user-1", email="ravi@acme.test", aud=CLIENT, iss=ISSUER, exp_in=300,
             key=None, kid=None, **extra):
        now = int(time.time())
        claims = {"iss": iss, "aud": aud, "sub": sub, "iat": now, "exp": now + exp_in, "nonce": nonce, **extra}
        if email is not None:
            claims["email"] = email
        return jwt.encode(claims, _pem(key or self.key).decode(), algorithm=self.alg,
                          headers={"kid": kid or self.kid})

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down", request=request)
        url = str(request.url)
        if url == f"{ISSUER}/.well-known/openid-configuration":
            self.hits["discovery"] += 1
            return httpx.Response(200, json={
                "issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize",
                "token_endpoint": f"{ISSUER}/token", "jwks_uri": f"{ISSUER}/keys",
                "id_token_signing_alg_values_supported": [self.alg], "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"]})
        if url == f"{ISSUER}/keys":
            self.hits["jwks"] += 1
            return httpx.Response(200, json={"keys": [self.jwk]})
        if url == f"{ISSUER}/token" and request.method == "POST":
            self.hits["token"] += 1
            form = parse_qs(request.content.decode())
            self.token_requests.append({"form": form, "auth": request.headers.get("authorization")})
            if form.get("code") != ["good-code"]:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "bad code"})
            return httpx.Response(200, json={"id_token": self.id_token, "access_token": "at-1", "token_type": "Bearer"})
        return httpx.Response(404, json={})


@pytest.fixture
def idp(monkeypatch):
    fake = FakeIdP()
    monkeypatch.setattr(svc, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(limiter, "enabled", False)
    svc.clear_cache()
    yield fake
    svc.clear_cache()


def provider(db, **kw):
    d = dict(name="Acme Entra", kind="entra", issuer=ISSUER, client_id=CLIENT, client_secret_enc=secretbox.seal(SECRET),
             scopes="openid email profile", allowed_domains=["acme.test"], password_off=False, is_active=True)
    d.update(kw)
    p = SsoProvider(**d)
    db.add(p)
    db.commit()
    return p


def person(db, name="Ravi", email="ravi@acme.test", role="employee", active=True):
    e = Employee(name=name, email=email, hashed_password="x", role=role, is_active=active)
    db.add(e)
    db.commit()
    return e


@pytest.fixture
def client(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core import errors as app_errors
    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import sso as router
    api = FastAPI()
    app_errors.install(api)
    api.include_router(router.router, prefix="/api")
    who = {"user": None}
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    c = TestClient(api)
    c.who = who
    return c


def begin(client, p, next_path="/leaves"):
    r = client.get(f"/api/sso/{p.id}/start", params={"next": next_path, "redirect_uri": REDIRECT})
    assert r.status_code == 200, r.text
    q = parse_qs(urlparse(r.json()["authorize_url"]).query)
    return q["state"][0], q["nonce"][0], q


# ─────────────────────────────────────────────────────────────── the flow

def test_valid_id_token_signs_in(db, idp, client):
    p = provider(db)
    ravi = person(db, email="Ravi@Acme.test")                 # stored with capitals: matched case-insensitively
    assert client.get("/api/sso/providers").json() == [{"id": p.id, "name": "Acme Entra", "kind": "entra",
                                                         "protocol": "oidc"}]
    state, nonce, q = begin(client, p)
    assert q["code_challenge_method"] == ["S256"] and q["client_id"] == [CLIENT] and q["redirect_uri"] == [REDIRECT]
    assert q["response_type"] == ["code"] and "openid" in q["scope"][0]
    row = db.query(SsoLoginState).filter_by(state=state).one()
    assert row.nonce == nonce and row.code_verifier and row.next_path == "/leaves"
    idp.id_token = idp.mint(nonce, email="RAVI@acme.test")
    r = client.post("/api/sso/callback", json={"code": "good-code", "state": state})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["employee_id"] == ravi.id and body["access_token"] and body["refresh_token"]
    assert body["next"] == "/leaves" and body["token_type"] == "bearer"
    assert db.query(RefreshToken).filter_by(employee_id=ravi.id).count() == 1
    # The PKCE verifier and the client secret (HTTP Basic) went to the token endpoint
    sent = idp.token_requests[-1]
    assert sent["form"]["code_verifier"] == [row.code_verifier] and sent["auth"].startswith("Basic ")
    ident = db.query(SsoIdentity).filter_by(employee_id=ravi.id).one()
    assert ident.subject == "idp-user-1" and ident.provider_id == p.id
    actions = [a.action for a in db.query(AuditLog).filter(AuditLog.performed_by == ravi.id)]
    assert "sso_login" in actions and "login" in actions


def test_discovery_and_jwks_are_cached(db, idp, client):
    p = provider(db)
    person(db)
    for _ in range(3):
        state, nonce, _q = begin(client, p)
        idp.id_token = idp.mint(nonce)
        assert client.post("/api/sso/callback", json={"code": "good-code", "state": state}).status_code == 200
    assert idp.hits["discovery"] == 1 and idp.hits["jwks"] == 1 and idp.hits["token"] == 3


def test_es256_tokens_are_accepted(db, monkeypatch, client):
    fake = FakeIdP("ES256")
    monkeypatch.setattr(svc, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(limiter, "enabled", False)
    svc.clear_cache()
    p = provider(db)
    ravi = person(db)
    state, nonce, _q = begin(client, p)
    fake.id_token = fake.mint(nonce)
    r = client.post("/api/sso/callback", json={"code": "good-code", "state": state})
    assert r.status_code == 200 and r.json()["employee_id"] == ravi.id
    svc.clear_cache()


def _refused(client, state, reason):
    r = client.post("/api/sso/callback", json={"code": "good-code", "state": state})
    assert r.status_code in (400, 403), r.text
    assert r.json()["code"] == f"sso_{reason}", r.json()
    return r


def test_bad_tokens_are_refused(db, idp, client):
    p = provider(db)
    person(db)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cases = [
        (lambda n: idp.mint(n, key=other), "bad_token"),                 # signed by someone else
        (lambda n: idp.mint(n, aud="another-app"), "bad_token"),        # for another app
        (lambda n: idp.mint(n, iss="https://evil.test"), "bad_token"),  # another issuer
        (lambda n: idp.mint(n, exp_in=-3600), "token_expired"),         # expired
        (lambda n: idp.mint("not-the-nonce"), "bad_nonce"),             # another sign-in's token
        (lambda n: idp.mint(n, kid="unknown-kid"), "bad_token"),        # a key the provider does not publish
    ]
    for make, reason in cases:
        state, nonce, _q = begin(client, p)
        idp.id_token = make(nonce)
        _refused(client, state, reason)
    fails = db.query(AuditLog).filter(AuditLog.action == "sso_login_failed").all()
    assert len(fails) == len(cases) and all(f.status == "failure" for f in fails)
    assert db.query(RefreshToken).count() == 0


def test_alg_none_and_hs256_are_refused(db, idp, client):
    p = provider(db)
    person(db)
    state, nonce, _q = begin(client, p)
    now = int(time.time())
    idp.id_token = jwt.encode({"iss": ISSUER, "aud": CLIENT, "sub": "x", "exp": now + 300, "nonce": nonce,
                               "email": "ravi@acme.test"}, SECRET, algorithm="HS256")
    _refused(client, state, "bad_token")


def test_replayed_and_unknown_state_refused(db, idp, client):
    p = provider(db)
    person(db)
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce)
    assert client.post("/api/sso/callback", json={"code": "good-code", "state": state}).status_code == 200
    _refused(client, state, "state_replayed")
    _refused(client, "no-such-state", "bad_state")
    # An expired state
    state, nonce, _q = begin(client, p)
    db.query(SsoLoginState).filter_by(state=state).one().expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    _refused(client, state, "state_expired")
    # A failed code exchange still uses the state up
    state, nonce, _q = begin(client, p)
    r = client.post("/api/sso/callback", json={"code": "bad-code", "state": state})
    assert r.status_code == 400 and r.json()["code"] == "sso_token_exchange_failed"
    _refused(client, state, "state_replayed")


def test_who_may_sign_in(db, idp, client):
    p = provider(db)
    person(db, name="Gone", email="gone@acme.test", active=False)
    blocked = person(db, name="Blocked", email="blocked@acme.test")
    db.add(ScimLink(employee_id=blocked.id, blocked_at=datetime.utcnow()))
    db.commit()
    for email, reason in (("nobody@acme.test", "unknown_email"), ("ravi@other.test", "domain_not_allowed"),
                          ("gone@acme.test", "inactive"), ("blocked@acme.test", "scim_blocked")):
        state, nonce, _q = begin(client, p)
        idp.id_token = idp.mint(nonce, email=email)
        r = _refused(client, state, reason)
        assert r.status_code == 403 and r.json()["detail"]
    reasons = [a.details["reason"] for a in db.query(AuditLog).filter(AuditLog.action == "sso_login_failed")]
    assert reasons == ["unknown_email", "domain_not_allowed", "inactive", "scim_blocked"]
    # An unverified email is refused too
    person(db)
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce, email_verified=False)
    _refused(client, state, "email_not_verified")
    # The provider said no (the person cancelled)
    r = client.post("/api/sso/callback", json={"error": "access_denied", "error_description": "User cancelled"})
    assert r.status_code == 400 and "User cancelled" in r.json()["detail"]


def test_entra_without_email_uses_preferred_username(db, idp, client):
    p = provider(db, allowed_domains=[])                      # [] = any domain
    ravi = person(db)
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce, email=None, preferred_username="Ravi@ACME.test")
    r = client.post("/api/sso/callback", json={"code": "good-code", "state": state})
    assert r.status_code == 200 and r.json()["employee_id"] == ravi.id


def test_start_checks(db, idp, client):
    p = provider(db)
    off = provider(db, name="Old Okta", kind="okta", is_active=False)
    assert [x["id"] for x in client.get("/api/sso/providers").json()] == [p.id]
    assert client.get(f"/api/sso/{off.id}/start", params={"redirect_uri": REDIRECT}).status_code == 404
    bad = client.get(f"/api/sso/{p.id}/start", params={"redirect_uri": "https://evil.test/steal"})
    assert bad.status_code == 400
    # An open redirect after sign-in is not possible
    state, _n, _q = begin(client, p, next_path="//evil.test/x")
    assert db.query(SsoLoginState).filter_by(state=state).one().next_path == "/dashboard"
    # The provider unreachable: a clear 502, never a crash
    svc.clear_cache()
    idp.down = True
    r = client.get(f"/api/sso/{p.id}/start", params={"redirect_uri": REDIRECT})
    assert r.status_code == 502 and r.json()["code"] == "sso_provider_unreachable"


def test_callback_get_works_too(db, idp, client):
    p = provider(db)
    ravi = person(db)
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce)
    r = client.get("/api/sso/callback", params={"code": "good-code", "state": state})
    assert r.status_code == 200 and r.json()["employee_id"] == ravi.id


# ─────────────────────────────────────────────────────────────── checks for auth.py

def test_password_login_blocked_and_break_glass(db, idp):
    first_hr = person(db, name="First HR", email="hr@acme.test", role="admin")
    second_hr = person(db, name="Second HR", email="hr2@acme.test", role="admin")
    ravi = person(db)
    outsider = person(db, name="Contractor", email="c@vendor.test")
    assert not svc.password_login_blocked(db, ravi)                 # no provider at all
    p = provider(db, password_off=False)
    assert not svc.password_login_blocked(db, ravi)                 # password still allowed
    p.password_off = True
    db.commit()
    assert svc.password_login_blocked(db, ravi)                     # @acme.test is an SSO domain
    assert svc.password_login_blocked(db, second_hr)
    assert not svc.password_login_blocked(db, first_hr)             # break-glass: the first HR account
    assert not svc.password_login_blocked(db, outsider)             # not an SSO user
    db.add(SsoIdentity(employee_id=outsider.id, provider_id=p.id, subject="c-1"))
    db.commit()
    assert svc.password_login_blocked(db, outsider)                 # signed in through it before
    p.is_active = False
    db.commit()
    assert not svc.password_login_blocked(db, ravi)                 # the provider turned off: passwords again
    assert not svc.password_login_blocked(db, None)


def test_sign_in_blocked(db):
    ravi = person(db)
    assert not svc.sign_in_blocked(db, ravi)
    link = ScimLink(employee_id=ravi.id, blocked_at=datetime.utcnow())
    db.add(link)
    db.commit()
    assert svc.sign_in_blocked(db, ravi)
    link.blocked_at = None
    db.commit()
    assert not svc.sign_in_blocked(db, ravi)


# ─────────────────────────────────────────────────────────────── HR settings

def test_hr_settings_never_show_the_secret(db, idp, client):
    hr = make_employee(db, "Hema", role="admin")
    client.who["user"] = hr
    body = {"name": "Acme Okta", "kind": "okta", "issuer": ISSUER + "/", "client_id": CLIENT, "client_secret": SECRET,
            "allowed_domains": ["@Acme.test", "acme.test"], "password_off": True}
    r = client.post("/api/sso/admin/providers", json=body)
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["client_secret"] == "set" and v["issuer"] == ISSUER and v["allowed_domains"] == ["acme.test"]
    assert SECRET not in r.text
    pid = v["id"]
    stored = db.get(SsoProvider, pid)
    assert stored.client_secret_enc != SECRET and secretbox.open_(stored.client_secret_enc) == SECRET
    listing = client.get("/api/sso/admin/providers")
    assert SECRET not in listing.text and listing.json()["scim_path"] == "/api/scim/v2"
    # An empty secret on edit keeps the stored one
    r = client.put(f"/api/sso/admin/providers/{pid}", json={**body, "client_secret": "", "name": "Acme SSO"})
    assert r.status_code == 200 and r.json()["client_secret"] == "set" and r.json()["name"] == "Acme SSO"
    assert secretbox.open_(db.get(SsoProvider, pid).client_secret_enc) == SECRET
    # Field errors
    for bad, field in (({"issuer": "http://idp.test"}, "issuer"), ({"scopes": "email profile"}, "scopes"),
                       ({"allowed_domains": ["not a domain"]}, "allowed_domains"), ({"kind": "saml"}, "kind")):
        r = client.post("/api/sso/admin/providers", json={**body, "name": "Other", **bad})
        assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == field, (bad, r.text)
    r = client.post("/api/sso/admin/providers", json={**body, "name": "acme sso"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "name"]
    # Test: discovery + JWKS found
    r = client.post(f"/api/sso/admin/providers/{pid}/test")
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["keys"] == 1
    assert r.json()["provider"]["last_test_ok"] is True and SECRET not in r.text
    # Test against a provider that cannot be reached: a clean error, stored
    idp.down = True
    r = client.post(f"/api/sso/admin/providers/{pid}/test")
    assert r.status_code == 200 and r.json()["ok"] is False and "reach" in r.json()["message"]
    actions = {a.action for a in db.query(AuditLog).filter(AuditLog.performed_by == hr.id)}
    assert {"sso_provider_created", "sso_provider_updated", "sso_provider_tested"} <= actions
    assert all(SECRET not in str(a.details) for a in db.query(AuditLog))
    # Not HR: refused
    client.who["user"] = make_employee(db, "Emp")
    assert client.get("/api/sso/admin/providers").status_code == 403
    client.who["user"] = hr
    assert client.delete(f"/api/sso/admin/providers/{pid}").status_code == 204
    assert db.get(SsoProvider, pid) is None


def test_callback_from_another_browser_is_refused(db, idp, client):
    """Roadmap 22: login CSRF. The state is good, but the callback comes without the starting
    browser's cookie (someone else's link opened in my browser): refused, and the state used up."""
    from fastapi.testclient import TestClient
    from app.services import sso as sso_svc
    p = provider(db)
    person(db)
    state, nonce, _q = begin(client, p)
    assert client.cookies.get(sso_svc.BROWSER_COOKIE)                 # the starting browser got the cookie
    assert db.query(SsoLoginState).filter_by(state=state).one().browser_hash
    idp.id_token = idp.mint(nonce)
    other = TestClient(client.app)                                    # a browser without that cookie
    r = other.post("/api/sso/callback", json={"code": "good-code", "state": state})
    assert r.status_code == 400 and r.json()["code"] == "sso_wrong_browser"
    _refused(client, state, "state_replayed")                         # used up: no second try
    # the same browser signs in
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce)
    assert client.post("/api/sso/callback", json={"code": "good-code", "state": state}).status_code == 200


def test_at_hash_is_checked_when_present():
    import base64
    import hashlib
    from app.services.sso import JWTClaimsError, _check_at_hash
    good = base64.urlsafe_b64encode(hashlib.sha256(b"tok").digest()[:16]).rstrip(b"=").decode()
    _check_at_hash({"at_hash": good}, "tok", "RS256")
    _check_at_hash({}, "tok", "RS256")                          # no claim: nothing to check
    with pytest.raises(JWTClaimsError):
        _check_at_hash({"at_hash": good}, "other", "RS256")


# ─────────────────────────────────────────────────────────────── 2026-12-08 sweep (M7)

def test_sweep_the_provider_account_is_pinned_to_its_first_employee(db, idp, client):
    p = provider(db)
    ravi = person(db)
    sita = person(db, name="Sita", email="sita@acme.test")
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce, sub="acct-1")
    assert client.post("/api/sso/callback", json={"code": "good-code", "state": state}).json()["employee_id"] == ravi.id
    state, nonce, _q = begin(client, p)                         # another account of the provider, Ravi's email
    idp.id_token = idp.mint(nonce, sub="acct-2")
    _refused(client, state, "already_linked")
    state, nonce, _q = begin(client, p)                         # acct-1's email changed to Sita's at the provider
    idp.id_token = idp.mint(nonce, sub="acct-1", email="sita@acme.test")
    r = client.post("/api/sso/callback", json={"code": "good-code", "state": state})
    assert r.status_code == 200 and r.json()["employee_id"] == ravi.id != sita.id
    assert db.query(SsoIdentity).filter_by(provider_id=p.id).count() == 1


def test_sweep_an_unverified_email_or_domain_is_refused(db, idp, client):
    p = provider(db)
    person(db)
    for claim in ({"email_verified": "false"}, {"xms_edov": False}, {"xms_edov": 0}):
        state, nonce, _q = begin(client, p)
        idp.id_token = idp.mint(nonce, **claim)
        _refused(client, state, "email_not_verified")
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce, email_verified=True, xms_edov=True)
    assert client.post("/api/sso/callback", json={"code": "good-code", "state": state}).status_code == 200


def test_sweep_hr_with_two_step_still_types_the_code_after_sso(db, idp, client, monkeypatch):
    from app.core.config import settings
    from app.services import mfa
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", True)
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    p = provider(db)
    hr = person(db, name="Hema", email="hema@acme.test", role="admin")
    secret = mfa.start_setup(db, hr)["secret"]
    mfa.confirm_setup(db, hr, mfa.totp(secret))
    state, nonce, _q = begin(client, p, next_path="/employees")
    idp.id_token = idp.mint(nonce, sub="hema-1", email="hema@acme.test")
    body = client.post("/api/sso/callback", json={"code": "good-code", "state": state}).json()
    assert body["mfa_required"] and body["mfa_token"] and "access_token" not in body and body["next"] == "/employees"
    assert db.query(RefreshToken).filter_by(employee_id=hr.id).count() == 0
    worker = person(db, name="Wasim", email="wasim@acme.test")
    state, nonce, _q = begin(client, p)
    idp.id_token = idp.mint(nonce, sub="wasim-1", email="wasim@acme.test")
    assert client.post("/api/sso/callback", json={"code": "good-code", "state": state}).json()["employee_id"] == worker.id
