"""
§66 phase 6: SAML 2.0 sign-in (python3-saml), next to OIDC (services/sso.py). SP-initiated only.

  sp_urls(provider, base)            the SP's entity id (its metadata address) and assertion consumer address
  sp_metadata(provider, base)        the SP metadata XML to give the identity provider
  start(db, provider, redirect_uri, next_path, browser)
                                     the IdP sign-in address with the AuthnRequest (HTTP-Redirect); the request id is
                                     kept as the login state's nonce, so the answer must be to this request
  accept(db, provider_id, saml_response, relay_state)
                                     the IdP posted back (HTTP-POST): signed by a configured certificate (response or
                                     assertion), for this SP (audience), to this address (destination, recipient), in
                                     time, InResponseTo this request, an assertion never seen before; the email and
                                     subject are kept on the login state with a one-time code, and the browser goes to
                                     the SPA's /sso/callback with it (sso.finish takes it from there, in that browser)
  read_metadata(xml=None, url=None)  the IdP's entity id, sign-in address and signing certificates
  cert_info(cert)                    a certificate's SHA-256 fingerprint and end date (for the screen)

Every refusal is an sso.SsoError with a stable reason (bad_signature, wrong_audience, wrong_destination, expired,
wrong_request, replayed, no_email, saml_invalid, ...), audited by the router like OIDC's.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlparse

from sqlalchemy.orm import Session

from app.models.sso import SamlAssertionSeen, SsoLoginState, SsoProvider
from app.services import sso
from app.services.sso import SsoError

BINDING_REDIRECT = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
BINDING_POST = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
NAMEID_UNSPECIFIED = "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified"
EMAIL_CLAIMS = ("http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress", "email", "mail", "emailAddress",
                "urn:oid:0.9.2342.19200300.100.1.3", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/upn")
MAX_METADATA = 1_000_000
CALLBACK = "/sso/callback"


def sp_urls(provider: SsoProvider, base: str) -> tuple[str, str]:
    base = base.rstrip("/")
    return f"{base}/api/sso/saml/{provider.id}/metadata", f"{base}/api/sso/saml/{provider.id}/acs"


def base_of(redirect_uri: str | None, request_base: str | None = None) -> str:
    """The app's public address: PUBLIC_APP_URL, else the SPA's (from its /sso/callback), else the request's."""
    from app.core.config import settings
    public = (getattr(settings, "PUBLIC_APP_URL", "") or "").strip().rstrip("/")
    if public:
        return public
    if redirect_uri and redirect_uri.endswith(CALLBACK):
        return redirect_uri[: -len(CALLBACK)]
    return (request_base or "").rstrip("/")


def _settings(provider: SsoProvider, base: str) -> dict:
    sp_id, acs = sp_urls(provider, base)
    certs = [c for c in (provider.saml_certs or []) if c]
    idp = {"entityId": provider.saml_entity_id or "",
           "singleSignOnService": {"url": provider.saml_sso_url or "", "binding": BINDING_REDIRECT}}
    if len(certs) > 1:
        idp["x509certMulti"] = {"signing": certs}
    elif certs:
        idp["x509cert"] = certs[0]
    return {"strict": True, "debug": False,
            "sp": {"entityId": sp_id, "assertionConsumerService": {"url": acs, "binding": BINDING_POST},
                   "NameIDFormat": NAMEID_UNSPECIFIED},
            "idp": idp,
            "security": {"authnRequestsSigned": False, "wantMessagesSigned": False, "wantAssertionsSigned": False,
                         "wantNameId": True, "requestedAuthnContext": False, "rejectDeprecatedAlgorithm": True,
                         "wantAttributeStatement": False, "allowRepeatAttributeName": True,
                         "allowSingleLabelDomains": True}}            # a local stack: http://localhost:5215


def _request_data(url: str, post: dict | None = None) -> dict:
    u = urlparse(url)
    https = u.scheme == "https"
    return {"https": "on" if https else "off", "http_host": u.hostname or "",
            "server_port": str(u.port or (443 if https else 80)), "script_name": u.path, "get_data": {},
            "post_data": post or {}}


def ready(provider: SsoProvider) -> bool:
    return bool(provider.saml_entity_id and provider.saml_sso_url and provider.saml_certs)


def sp_metadata(provider: SsoProvider, base: str) -> str:
    from onelogin.saml2.settings import OneLogin_Saml2_Settings
    return OneLogin_Saml2_Settings(_settings(provider, base), sp_validation_only=True).get_sp_metadata()


def start(db: Session, provider: SsoProvider, redirect_uri: str, next_path: str | None = None,
          browser: str | None = None) -> str:
    from onelogin.saml2.auth import OneLogin_Saml2_Auth
    if not provider.is_active:
        raise SsoError("provider_inactive", "This sign-in option is turned off", 404)
    if not ready(provider):
        raise SsoError("not_set_up", "This sign-in option is not set up yet. Ask HR.", 409)
    base = base_of(redirect_uri)
    state = secrets.token_urlsafe(32)
    auth = OneLogin_Saml2_Auth(_request_data(sp_urls(provider, base)[1]), _settings(provider, base))
    url = auth.login(return_to=state)
    now = datetime.utcnow()
    db.query(SsoLoginState).filter(SsoLoginState.expires_at < now - timedelta(hours=1)).delete(synchronize_session=False)
    db.add(SsoLoginState(state=state, nonce=auth.get_last_request_id(), code_verifier="saml", provider_id=provider.id,
                         redirect_uri=redirect_uri, next_path=sso._safe_next(next_path), created_at=now,
                         expires_at=now + timedelta(minutes=sso.STATE_MINUTES), browser_hash=sso.browser_hash(browser)))
    db.commit()
    return url


def _reason(text: str) -> str:
    t = (text or "").lower()
    for words, reason in ((("signature", "signed"), "bad_signature"), (("audience",), "wrong_audience"),
                          (("destination", "recipient", "received at"), "wrong_destination"),
                          (("inresponseto",), "wrong_request"),
                          (("expired", "timestamp", "notonorafter", "notbefore", "too early", "too late"), "expired"),
                          (("dtd", "entity", "entities"), "bad_xml")):
        if any(w in t for w in words):
            return reason
    return "saml_invalid"


def _email(auth) -> str:
    name_id = (auth.get_nameid() or "").strip()
    if "@" in name_id:
        return name_id.lower()
    attrs = auth.get_attributes() or {}
    lower = {k.lower(): v for k, v in attrs.items()}
    for claim in EMAIL_CLAIMS:
        vals = attrs.get(claim) or lower.get(claim.lower()) or []
        for v in (vals if isinstance(vals, list) else [vals]):
            if v and "@" in str(v):
                return str(v).strip().lower()
    raise SsoError("no_email", "Your identity provider did not share your work email address. Ask HR.", 403)


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def accept(db: Session, provider_id: int, saml_response: str | None, relay_state: str | None) -> tuple[str, dict]:
    """(the SPA address to send the browser to, details for the audit). Raises SsoError (with .state when known)."""
    from onelogin.saml2.auth import OneLogin_Saml2_Auth
    if not saml_response or not relay_state:
        raise SsoError("bad_request", "The sign-in did not come back complete. Please try again.")
    st = db.query(SsoLoginState).filter(SsoLoginState.state == relay_state,
                                        SsoLoginState.provider_id == provider_id).first()
    now = datetime.utcnow()
    if st is None or st.code_verifier != "saml":
        raise SsoError("bad_state", "This sign-in link is not valid. Start again from the sign-in page.")
    err_state = st.redirect_uri
    if st.used_at is not None or st.saml_result:
        raise _at(SsoError("state_replayed", "This sign-in was already used. Start again from the sign-in page."),
                  err_state)
    if st.expires_at < now:
        raise _at(SsoError("state_expired", "The sign-in took too long. Start again from the sign-in page."), err_state)
    provider = db.get(SsoProvider, provider_id)
    if provider is None or not provider.is_active or provider.protocol != "saml":
        raise _at(SsoError("provider_inactive", "This sign-in option is turned off."), err_state)
    base = base_of(st.redirect_uri)
    audit = {"provider": provider.name, "provider_id": provider.id, "protocol": "saml"}
    auth = OneLogin_Saml2_Auth(_request_data(sp_urls(provider, base)[1], {"SAMLResponse": saml_response,
                                                                          "RelayState": relay_state}),
                               _settings(provider, base))
    try:
        auth.process_response(request_id=st.nonce)
    except Exception as e:  # noqa: BLE001  (a malformed answer: the library raises instead of listing it)
        raise _at(SsoError(_reason(str(e)), "Your identity provider's answer could not be checked. Ask HR.", 403),
                  err_state, {**audit, "detail": str(e)[:200]})
    if auth.get_errors() or not auth.is_authenticated():
        why = auth.get_last_error_reason() or ", ".join(auth.get_errors())
        raise _at(SsoError(_reason(why), "Your identity provider's answer was refused. Ask HR.", 403), err_state,
                  {**audit, "detail": str(why)[:200]})
    aid = auth.get_last_assertion_id() or ""
    if not aid:
        raise _at(SsoError("saml_invalid", "Your identity provider's answer was refused. Ask HR.", 403), err_state, audit)
    db.query(SamlAssertionSeen).filter(SamlAssertionSeen.expires_at < now).delete(synchronize_session=False)
    if db.query(SamlAssertionSeen.id).filter_by(provider_id=provider.id, assertion_id=aid[:200]).first():
        raise _at(SsoError("replayed", "This sign-in answer was already used. Start again from the sign-in page.", 403),
                  err_state, audit)
    until = auth.get_last_assertion_not_on_or_after()
    db.add(SamlAssertionSeen(provider_id=provider.id, assertion_id=aid[:200],
                             expires_at=max(datetime.utcfromtimestamp(until) if until else now, now)
                             + timedelta(hours=1)))
    email = _email(auth)
    code = secrets.token_urlsafe(32)
    st.saml_result = {"code": _hash(code), "email": email, "subject": f"saml:{(auth.get_nameid() or email)[:240]}"}
    db.commit()
    return f"{st.redirect_uri}?{urlencode({'code': code, 'state': st.state})}", {**audit, "email": email}


def take_result(st: SsoLoginState, code: str) -> tuple[str, str]:
    """For sso.finish: the one-time code from accept() -> (email, subject)."""
    import hmac
    r = st.saml_result or {}
    if not r.get("code") or not hmac.compare_digest(r["code"], _hash(code or "")):
        raise SsoError("bad_state", "This sign-in link is not valid. Start again from the sign-in page.")
    return r["email"], r["subject"]


def _at(err: SsoError, redirect_uri: str | None, audit: dict | None = None) -> SsoError:
    err.redirect_uri = redirect_uri
    err.audit = audit or {}
    return err


def read_metadata(xml: str | None = None, url: str | None = None) -> dict:
    """{entity_id, sso_url, certs} from the IdP's metadata (XML, or fetched from its address)."""
    from onelogin.saml2.idp_metadata_parser import OneLogin_Saml2_IdPMetadataParser
    if url:
        if not url.lower().startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise SsoError("bad_metadata", "The metadata address is an https:// address")
        try:
            with sso._client() as c:
                r = c.get(url, headers={"Accept": "application/samlmetadata+xml, application/xml, text/xml"})
        except Exception as exc:  # noqa: BLE001
            raise SsoError("provider_unreachable", f"Could not read the metadata ({type(exc).__name__})", 502)
        if r.status_code != 200 or len(r.content) > MAX_METADATA:
            raise SsoError("provider_unreachable", f"The metadata address answered HTTP {r.status_code}", 502)
        xml = r.text
    if not xml or len(xml) > MAX_METADATA:
        raise SsoError("bad_metadata", "Paste the identity provider's metadata XML, or its address")
    try:
        data = OneLogin_Saml2_IdPMetadataParser.parse(xml, required_sso_binding=BINDING_REDIRECT)
    except Exception as exc:  # noqa: BLE001
        raise SsoError("bad_metadata", f"The metadata could not be read ({type(exc).__name__})")
    idp = data.get("idp") or {}
    certs = list((idp.get("x509certMulti") or {}).get("signing") or []) or ([idp["x509cert"]] if idp.get("x509cert") else [])
    out = {"entity_id": idp.get("entityId"), "sso_url": (idp.get("singleSignOnService") or {}).get("url"),
           "certs": [c.strip() for c in certs if c][:2]}
    if not (out["entity_id"] and out["sso_url"] and out["certs"]):
        raise SsoError("bad_metadata", "The metadata has no entity id, HTTP-Redirect sign-in address or signing "
                                       "certificate")
    return out


def clean_cert(text: str) -> str:
    """A certificate as base64 DER (PEM headers and spaces taken out); ValueError when it is not one."""
    from cryptography import x509
    body = "".join(line for line in (text or "").strip().splitlines() if "-----" not in line)
    body = "".join(body.split())
    x509.load_der_x509_certificate(base64.b64decode(body, validate=True))
    return body


def cert_info(cert: str) -> dict:
    from cryptography import x509
    try:
        der = base64.b64decode(clean_cert(cert))
        c = x509.load_der_x509_certificate(der)
        fp = hashlib.sha256(der).hexdigest().upper()
        return {"fingerprint": ":".join(fp[i:i + 2] for i in range(0, len(fp), 2)),
                "valid_until": c.not_valid_after_utc.date().isoformat(), "subject": c.subject.rfc4514_string()[:120]}
    except Exception:  # noqa: BLE001
        return {"fingerprint": None, "valid_until": None, "subject": "not a certificate"}
