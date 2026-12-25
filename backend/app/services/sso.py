"""
Phase 17 B: OpenID Connect single sign-on (authorization code flow + PKCE).

Microsoft Entra ID, Google Workspace, Okta or any OIDC provider. httpx + PyJWT, nothing new.

  start(db, provider, redirect_uri, next)   the provider's authorize URL; state, nonce and the PKCE
                                            verifier are kept server-side (SsoLoginState, 10 min, once)
  finish(db, code, state)                   the code -> tokens at the provider, the ID token verified
                                            (signature RS256/ES256 against the provider's JWKS, iss, aud,
                                            exp, nonce), then the employee by work email
  test_provider(db, provider)               "Test": fetch discovery + JWKS and say what was found
  password_login_blocked(db, employee)      for auth.login: "password sign-in off for SSO users"
                                            (the first HR account always may: break-glass)
  sign_in_blocked(db, employee)             for auth.login / refresh and here: the identity provider
                                            deactivated this person through SCIM

Discovery documents and JWKS are cached for an hour; an ID token signed with a key id we do not
know refetches the JWKS once (a provider rotating its keys), at most once a minute.

Every refusal raises SsoError with a stable reason (unknown_email, inactive, domain_not_allowed,
...); the router audits it and the sign-in page shows the message.

§66 phase 6: a provider with protocol "saml" starts and is checked in services/saml.py; finish() takes its
checked answer (a one-time code) and then follows the same rules as OIDC from the email on.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode, urlparse

import httpx
import jwt
from jwt import PyJWTError as JWTError
from jwt.exceptions import (ExpiredSignatureError, ImmatureSignatureError, InvalidAudienceError,
                            InvalidIssuedAtError, InvalidIssuerError, MissingRequiredClaimError)

JWTClaimsError = (InvalidAudienceError, InvalidIssuerError, ImmatureSignatureError, InvalidIssuedAtError,
                  MissingRequiredClaimError)
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.sso import ScimLink, SsoIdentity, SsoLoginState, SsoProvider
from app.services import secretbox

STATE_MINUTES = 10
CACHE_SECONDS = 3600
JWKS_REFETCH_SECONDS = 60
ALGORITHMS = ("RS256", "ES256", "RS384", "RS512", "ES384")
LEEWAY = 60                       # seconds of clock difference allowed on exp / iat / nbf
DEFAULT_SCOPES = "openid email profile"

# Tests put an httpx.MockTransport here: no test ever reaches a real identity provider.
_transport: httpx.BaseTransport | None = None
_lock = threading.Lock()
_discovery: dict[str, tuple[float, dict]] = {}
_jwks: dict[str, tuple[float, list[dict]]] = {}


class SsoError(Exception):
    def __init__(self, reason: str, message: str, status: int = 400):
        super().__init__(message)
        self.reason, self.message, self.status = reason, message, status


def clear_cache() -> None:
    with _lock:
        _discovery.clear()
        _jwks.clear()


def _client() -> httpx.Client:
    return httpx.Client(transport=_transport, timeout=8, follow_redirects=False)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def norm_issuer(issuer: str | None) -> str:
    return (issuer or "").strip().rstrip("/")


# ─────────────────────────────────────────────────────────────── discovery and keys

def _get_json(url: str, what: str) -> dict:
    if not url.lower().startswith("https://") and not url.lower().startswith("http://"):
        raise SsoError("provider_unreachable", f"The {what} address is not a web address")
    try:
        with _client() as c:
            r = c.get(url, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise SsoError("provider_unreachable", f"Could not reach the identity provider for its {what} "
                                               f"({type(exc).__name__})", 502)
    if r.status_code != 200:
        raise SsoError("provider_unreachable", f"The identity provider answered HTTP {r.status_code} for its {what}", 502)
    try:
        data = r.json()
    except ValueError:
        raise SsoError("provider_unreachable", f"The identity provider's {what} is not JSON", 502)
    if not isinstance(data, dict):
        raise SsoError("provider_unreachable", f"The identity provider's {what} is not a JSON object", 502)
    return data


def discovery(issuer: str, force: bool = False) -> dict:
    """{issuer}/.well-known/openid-configuration, cached for an hour."""
    iss = norm_issuer(issuer)
    now = time.monotonic()
    with _lock:
        hit = _discovery.get(iss)
        if hit and not force and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    doc = _get_json(f"{iss}/.well-known/openid-configuration", "discovery document")
    if norm_issuer(doc.get("issuer")) != iss:
        raise SsoError("issuer_mismatch", f"The discovery document is for issuer '{doc.get('issuer')}', not '{iss}'. "
                                          "Enter the issuer exactly as the provider shows it.", 502)
    for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not doc.get(k):
            raise SsoError("provider_unreachable", f"The discovery document has no {k}", 502)
    with _lock:
        _discovery[iss] = (now, doc)
    return doc


def jwks(uri: str, force: bool = False) -> list[dict]:
    now = time.monotonic()
    with _lock:
        hit = _jwks.get(uri)
        if hit and (now - hit[0] < (JWKS_REFETCH_SECONDS if force else CACHE_SECONDS)):
            return hit[1]
    keys = _get_json(uri, "signing keys (JWKS)").get("keys")
    if not isinstance(keys, list) or not keys:
        raise SsoError("provider_unreachable", "The identity provider published no signing keys", 502)
    with _lock:
        _jwks[uri] = (now, keys)
    return keys


def _key_for(doc: dict, kid: str | None, alg: str) -> dict:
    def pick(keys):
        usable = [k for k in keys if k.get("use", "sig") == "sig" and k.get("kty") in ("RSA", "EC")]
        if kid:
            return next((k for k in usable if k.get("kid") == kid), None)
        fam = "RSA" if alg.startswith("RS") else "EC"
        same = [k for k in usable if k.get("kty") == fam]
        return same[0] if len(same) == 1 else None
    key = pick(jwks(doc["jwks_uri"]))
    if key is None:                                 # the provider rotated its keys: look once more
        key = pick(jwks(doc["jwks_uri"], force=True))
    if key is None:
        raise SsoError("bad_token", "The sign-in token was signed with a key the identity provider does not publish")
    return key


# ─────────────────────────────────────────────────────────────── the flow

def _safe_next(next_path: str | None) -> str:
    n = (next_path or "").strip()
    if not n.startswith("/") or n.startswith("//") or "\\" in n or n.startswith(("/login", "/sso")) or len(n) > 200:
        return "/dashboard"
    return n


def redirect_uri_for(origin_uri: str | None) -> str:
    """The SPA's /sso/callback: PUBLIC_APP_URL when set, else the one the browser sent (checked)."""
    from app.core.config import settings
    base = (getattr(settings, "PUBLIC_APP_URL", "") or "").strip().rstrip("/")
    if base:
        return f"{base}/sso/callback"
    u = urlparse((origin_uri or "").strip())
    if u.scheme not in ("http", "https") or not u.netloc or u.path != "/sso/callback" or u.query or u.fragment:
        raise SsoError("bad_request", "The sign-in page sent a wrong return address")
    return f"{u.scheme}://{u.netloc}/sso/callback"


BROWSER_COOKIE = "hrms_sso"


def browser_hash(value: str | None) -> str | None:
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def start(db: Session, provider: SsoProvider, redirect_uri: str, next_path: str | None = None,
          browser: str | None = None) -> str:
    """`browser`: the random value put in the starting browser's cookie (roadmap 22): the callback
    is accepted only from that browser, so nobody can sign someone in as themselves (login CSRF)."""
    if getattr(provider, "protocol", "oidc") == "saml":                # §66 phase 6
        from app.services import saml
        return saml.start(db, provider, redirect_uri, next_path, browser)
    if not provider.is_active:
        raise SsoError("provider_inactive", "This sign-in option is turned off", 404)
    doc = discovery(provider.issuer)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    now = datetime.utcnow()
    db.query(SsoLoginState).filter(SsoLoginState.expires_at < now - timedelta(hours=1)).delete(synchronize_session=False)
    db.add(SsoLoginState(state=state, nonce=nonce, code_verifier=verifier, provider_id=provider.id,
                         redirect_uri=redirect_uri, next_path=_safe_next(next_path), created_at=now,
                         expires_at=now + timedelta(minutes=STATE_MINUTES), browser_hash=browser_hash(browser)))
    db.commit()
    params = {"response_type": "code", "client_id": provider.client_id, "redirect_uri": redirect_uri,
              "scope": provider.scopes or DEFAULT_SCOPES, "state": state, "nonce": nonce,
              "code_challenge": challenge, "code_challenge_method": "S256"}
    if provider.kind == "google":
        params["prompt"] = "select_account"
    if provider.kind == "entra":
        params["response_mode"] = "query"
    if len(provider.allowed_domains or []) == 1 and provider.kind in ("google", "entra"):
        params["hd" if provider.kind == "google" else "domain_hint"] = provider.allowed_domains[0]
    sep = "&" if "?" in doc["authorization_endpoint"] else "?"
    return f"{doc['authorization_endpoint']}{sep}{urlencode(params)}"


def _exchange(provider: SsoProvider, doc: dict, code: str, st: SsoLoginState) -> dict:
    secret = secretbox.open_(provider.client_secret_enc)
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": st.redirect_uri,
            "client_id": provider.client_id, "code_verifier": st.code_verifier}
    headers = {"Accept": "application/json"}
    methods = doc.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    if secret:
        if "client_secret_basic" in methods:
            pair = f"{quote(provider.client_id, safe='')}:{quote(secret, safe='')}"
            headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
        else:
            data["client_secret"] = secret
    try:
        with _client() as c:
            r = c.post(doc["token_endpoint"], data=data, headers=headers)
    except httpx.HTTPError as exc:
        raise SsoError("provider_unreachable", f"Could not reach the identity provider ({type(exc).__name__}). "
                                               "Try again in a moment.", 502)
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code != 200 or not isinstance(body, dict) or not body.get("id_token"):
        why = (body.get("error_description") or body.get("error") or f"HTTP {r.status_code}") if isinstance(body, dict) else ""
        raise SsoError("token_exchange_failed", f"The identity provider did not accept the sign-in: {str(why)[:200]}")
    return body


def _check_at_hash(claims: dict, access_token: str | None, alg: str) -> None:
    """OIDC at_hash: the left half of the access token's hash (the alg's SHA size), base64url, when both are there."""
    if "at_hash" not in claims or not access_token:
        return
    digest = hashlib.new("sha" + alg[2:], access_token.encode("ascii")).digest()
    want = base64.urlsafe_b64encode(digest[: len(digest) // 2]).rstrip(b"=").decode()
    if not hmac.compare_digest(want, str(claims["at_hash"])):
        raise InvalidAudienceError("at_hash does not match the access token")


def verify_id_token(provider: SsoProvider, doc: dict, id_token: str, nonce: str, access_token: str | None = None) -> dict:
    try:
        header = jwt.get_unverified_header(id_token)
    except JWTError:
        raise SsoError("bad_token", "The sign-in token is not readable")
    alg = header.get("alg")
    if alg not in ALGORITHMS:
        raise SsoError("bad_token", f"The sign-in token uses an algorithm that is not allowed ({alg})")
    key = _key_for(doc, header.get("kid"), alg)
    try:
        signing_key = jwt.PyJWK(key, algorithm=alg).key
    except Exception:
        raise SsoError("bad_token", "The identity provider's signing key is not usable")
    try:
        claims = jwt.decode(id_token, signing_key, algorithms=[alg], audience=provider.client_id,
                            issuer=doc.get("issuer"), leeway=LEEWAY)
        _check_at_hash(claims, access_token, alg)
    except ExpiredSignatureError:
        raise SsoError("token_expired", "The sign-in took too long. Please try again.")
    except JWTClaimsError as exc:
        raise SsoError("bad_token", f"The sign-in token is not for this app ({exc})")
    except JWTError:
        raise SsoError("bad_token", "The sign-in token's signature is not valid")
    if "exp" not in claims:
        raise SsoError("bad_token", "The sign-in token has no expiry")
    aud = claims.get("aud")
    if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != provider.client_id:
        raise SsoError("bad_token", "The sign-in token is not for this app (azp)")
    if not hmac.compare_digest(str(claims.get("nonce") or ""), nonce):
        raise SsoError("bad_nonce", "The sign-in token does not belong to this sign-in. Please try again.")
    if not claims.get("sub"):
        raise SsoError("bad_token", "The sign-in token names nobody (no sub)")
    return claims


def email_of(provider: SsoProvider, claims: dict) -> str:
    email = claims.get("email")
    if not email and provider.kind in ("entra", "generic"):
        # Entra leaves `email` out when the mailbox field is empty; the sign-in name is the work email
        email = claims.get("preferred_username") or claims.get("upn")
    email = (email or "").strip().lower()
    if "@" not in email:
        raise SsoError("no_email", "Your identity provider did not share your work email address. Ask HR.", 403)
    # When the provider sends it, it must say verified. Entra never sends email_verified: its optional
    # xms_edov (the email's domain is verified by its owner) is checked when present. Google, Okta and
    # most generic providers send email_verified.
    for claim in ("email_verified", "xms_edov"):
        verified = claims.get(claim)
        if verified is not None and str(verified).lower() not in ("true", "1"):
            raise SsoError("email_not_verified", "Your work email is not verified with your identity provider.", 403)
    return email


def domain_allowed(provider: SsoProvider, email: str) -> bool:
    allowed = [d.strip().lower().lstrip("@") for d in (provider.allowed_domains or []) if d and d.strip()]
    return not allowed or email.rsplit("@", 1)[-1] in allowed


def find_employee(db: Session, email: str) -> Employee | None:
    return db.query(Employee).filter(func.lower(Employee.email) == email.lower()).order_by(Employee.id).first()


def finish(db: Session, code: str, state: str, browser: str | None = None) -> tuple[Employee, SsoProvider, str, dict]:
    """The provider sent the person back: (employee, provider, next path, details for the audit).
    `browser`: the cookie of this browser; it must be the one that started the sign-in."""
    if not code or not state:
        raise SsoError("bad_request", "The sign-in did not come back complete. Please try again.")
    st = db.query(SsoLoginState).filter(SsoLoginState.state == state).first()
    now = datetime.utcnow()
    if st is None:
        raise SsoError("bad_state", "This sign-in link is not valid. Start again from the sign-in page.")
    if st.used_at is not None:
        raise SsoError("state_replayed", "This sign-in was already used. Start again from the sign-in page.")
    st.used_at = now                       # once, whatever happens next
    db.commit()
    if st.browser_hash and not hmac.compare_digest(st.browser_hash, browser_hash(browser) or ""):
        raise SsoError("wrong_browser", "This sign-in was started in another browser or tab session. "
                                        "Start again from the sign-in page.")
    if st.expires_at < now:
        raise SsoError("state_expired", "The sign-in took too long. Start again from the sign-in page.")
    provider = db.get(SsoProvider, st.provider_id)
    if provider is None or not provider.is_active:
        raise SsoError("provider_inactive", "This sign-in option is turned off.")
    if st.code_verifier == "saml":                  # §66 phase 6: checked by saml.accept, handed over once here
        from app.services import saml
        email, subject = saml.take_result(st, code)
        audit = {"provider": provider.name, "provider_id": provider.id, "email": email, "protocol": "saml"}
    else:
        doc = discovery(provider.issuer)
        tokens = _exchange(provider, doc, code, st)
        claims = verify_id_token(provider, doc, tokens["id_token"], st.nonce, tokens.get("access_token"))
        email = email_of(provider, claims)
        subject = str(claims["sub"])[:255]
        audit = {"provider": provider.name, "provider_id": provider.id, "email": email}
    if not domain_allowed(provider, email):
        raise _with(SsoError("domain_not_allowed", f"Sign-in with {provider.name} is not set up for "
                                                   f"@{email.rsplit('@', 1)[-1]} addresses. Ask HR.", 403), audit)
    # 2026-12-08 sweep: the provider's account (sub) is pinned to the employee it first signed in as; the
    # email finds the employee only the first time, and an employee already linked to another account
    # of this provider is refused (an email changed at the provider can't take over someone else)
    ident = db.query(SsoIdentity).filter_by(provider_id=provider.id, subject=subject).first()
    emp = db.get(Employee, ident.employee_id) if ident is not None else find_employee(db, email)
    if emp is None:
        raise _with(SsoError("unknown_email", f"There is no employee with the work email {email}. Ask HR to add "
                                              "you, or to put this email on your record.", 403), audit)
    audit["employee_id"] = emp.id
    if ident is None and db.query(SsoIdentity.id).filter(SsoIdentity.provider_id == provider.id,
                                                         SsoIdentity.employee_id == emp.id).first() is not None:
        raise _with(SsoError("already_linked", f"This work email is linked to another {provider.name} account. "
                                               "Ask HR.", 403), audit, emp)
    if not emp.is_active:
        raise _with(SsoError("inactive", "Your account is not active. Ask HR.", 403), audit, emp)
    if sign_in_blocked(db, emp):
        raise _with(SsoError("scim_blocked", "Your account was turned off by your company's identity provider. "
                                             "Ask HR.", 403), audit, emp)
    from app.services.company_profile import signin_refuses
    if signin_refuses(db, emp, "sso"):                                  # 53: the company's sign-in ways
        raise _with(SsoError("company_sso_off", "Your company does not use Google or Microsoft sign-in. Sign in with "
                                                "your password or a code.", 403), audit, emp)
    from app.core.dependencies import portal_access_error
    blocked = portal_access_error(emp)
    if blocked:
        raise _with(SsoError("portal_access", blocked, 403), audit, emp)
    if ident is None:
        ident = SsoIdentity(provider_id=provider.id, subject=subject, employee_id=emp.id)
        db.add(ident)
    ident.email, ident.last_login_at = email, now
    db.commit()
    return emp, provider, st.next_path or "/dashboard", audit


def _with(err: SsoError, audit: dict, emp: Employee | None = None) -> SsoError:
    err.audit = audit
    err.employee = emp
    return err


# ─────────────────────────────────────────────────────────────── "Test"

def _test_saml(provider: SsoProvider) -> dict:
    """§66 phase 6: the stored set-up, the certificates' end dates, and (with a metadata address) whether the
    identity provider's metadata still says the same."""
    from app.services import saml
    out: dict[str, Any] = {"ok": False, "protocol": "saml"}
    if not saml.ready(provider):
        return {**out, "message": "Not set up: the entity id, sign-in address and a certificate are needed"}
    certs = [saml.cert_info(c) for c in provider.saml_certs or []]
    warn = []
    soon = date.today() + timedelta(days=30)
    for c in certs:
        if c["valid_until"] and date.fromisoformat(c["valid_until"]) <= soon:
            warn.append(f"A certificate ends on {c['valid_until']}")
    if provider.saml_metadata_url:
        try:
            meta = saml.read_metadata(url=provider.saml_metadata_url)
            if (meta["entity_id"] != provider.saml_entity_id or meta["sso_url"] != provider.saml_sso_url
                    or set(meta["certs"]) != set(provider.saml_certs or [])):
                warn.append("The identity provider's metadata changed: open the option and Save to use it")
        except SsoError as e:
            warn.append(e.message)
    return {**out, "ok": True, "entity_id": provider.saml_entity_id, "sso_url": provider.saml_sso_url,
            "certificates": certs, "warnings": warn,
            "message": f"Set up: {len(certs)} signing certificate(s)" + (f". {'; '.join(warn)}" if warn else "")}


def test_provider(db: Session, provider: SsoProvider) -> dict:
    """Fetch discovery + JWKS (fresh) and say what was found; stored on the provider."""
    out: dict[str, Any] = {"ok": False}
    if getattr(provider, "protocol", "oidc") == "saml":
        out = _test_saml(provider)
        provider.last_test_at = datetime.utcnow()
        provider.last_test_ok = out["ok"]
        provider.last_test_message = out["message"][:300]
        db.commit()
        return out
    try:
        doc = discovery(provider.issuer, force=True)
        keys = _fresh_jwks(doc["jwks_uri"])
        algs = doc.get("id_token_signing_alg_values_supported") or []
        out.update(ok=True, issuer=doc.get("issuer"), authorization_endpoint=doc.get("authorization_endpoint"),
                   token_endpoint=doc.get("token_endpoint"), jwks_uri=doc.get("jwks_uri"),
                   keys=len(keys), key_types=sorted({k.get("kty") for k in keys if k.get("kty")}),
                   signing_algorithms=algs, pkce=doc.get("code_challenge_methods_supported") or [],
                   scopes_supported=(doc.get("scopes_supported") or [])[:20],
                   client_secret="set" if provider.client_secret_enc else "not set")
        usable = [a for a in algs if a in ALGORITHMS] if algs else list(ALGORITHMS)
        warn = []
        if not usable:
            warn.append(f"The provider signs with {', '.join(algs)}; this app accepts {', '.join(ALGORITHMS[:2])}")
        if out["pkce"] and "S256" not in out["pkce"]:
            warn.append("The provider does not list PKCE S256")
        if not provider.client_secret_enc:
            warn.append("No client secret is set (fine only for a public client)")
        out["warnings"] = warn
        out["message"] = f"Found the provider: {len(keys)} signing key(s)" + (f". {'; '.join(warn)}" if warn else "")
    except SsoError as e:
        out.update(ok=False, message=e.message)
    provider.last_test_at = datetime.utcnow()
    provider.last_test_ok = out["ok"]
    provider.last_test_message = out["message"][:300]
    db.commit()
    return out


def _fresh_jwks(uri: str) -> list[dict]:
    with _lock:
        _jwks.pop(uri, None)
    return jwks(uri)


# ─────────────────────────────────────────────────────────────── checks for auth.py

def _break_glass_id(db: Session) -> int | None:
    row = (db.query(Employee.id).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
           .order_by(Employee.id).first())
    return row[0] if row else None


def password_login_blocked(db: Session, employee: Employee) -> bool:
    """True when this person must sign in through SSO: an active provider has "password sign-in off for
    SSO users" and the person is one of its users (their email domain is one of its domains, or they
    signed in through it before). The first HR account (lowest id, role admin) is never blocked."""
    if employee is None:
        return False
    try:
        providers = db.query(SsoProvider).filter(SsoProvider.is_active == True, SsoProvider.password_off == True).all()  # noqa: E712
        if not providers:
            return False
        if employee.id == _break_glass_id(db):
            return False
        email = (employee.email or "").lower()
        used = {pid for (pid,) in db.query(SsoIdentity.provider_id).filter(SsoIdentity.employee_id == employee.id)}
        for p in providers:
            domains = [d.strip().lower().lstrip("@") for d in (p.allowed_domains or []) if d and d.strip()]
            if (domains and "@" in email and email.rsplit("@", 1)[-1] in domains) or p.id in used:
                return True
        return False
    except Exception:            # the tables missing (an old database): never lock anyone out
        db.rollback()
        return False


def sign_in_blocked(db: Session, employee: Employee) -> bool:
    """True when the identity provider deactivated this person through SCIM (until it reactivates them)."""
    if employee is None:
        return False
    try:
        return db.query(ScimLink.id).filter(ScimLink.employee_id == employee.id,
                                            ScimLink.blocked_at.isnot(None)).first() is not None
    except Exception:
        db.rollback()
        return False
