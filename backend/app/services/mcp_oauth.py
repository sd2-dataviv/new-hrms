"""AI-3 (2026-11-26): the HRMS as the OAuth 2.1 server of its own /mcp, for outside AI apps.

The MCP SDK (via fastmcp's OAuthProvider, app/mcp/auth.py) speaks the protocol: metadata (RFC 8414 /
RFC 9728), registration (RFC 7591), /authorize with PKCE S256, /token, /revoke (RFC 7009). This module keeps
the state and the rules:

- A registered app is "pending" until HR approves it (HR can do it right on the consent page).
- Who may connect: HR only (default) or everyone, each with their own permissions (app setting "mcp_oauth").
- Scopes: mcp:read always; mcp:write only when HR allowed it for that app; delete tools never (app/mcp/guard.py).
- Codes: once, 60 s. Access tokens: 1 h. Refresh tokens: 30 days, rotated on every use; a used one coming
  back ends the whole grant; a grant unused for 14 days ends. Only sha256 hashes are stored.
- The AI Assistant inside the HRMS signs its /mcp calls with a short JWT for audience INTERNAL_AUD (which
  the HR API refuses); a normal sign-in JWT is not accepted on /mcp.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import jwt
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.oauth import OAuthClient, OAuthGrant, OAuthRequest, OAuthToken
from app.services import secretbox
from app.services.audit_service import log_action

READ, WRITE = "mcp:read", "mcp:write"
SCOPES = [READ, WRITE]
CODE_SECONDS = 60
ACCESS_SECONDS = 3600
REFRESH_DAYS = 30
IDLE_DAYS = 14
REQUEST_MINUTES = 10
MAX_PENDING_CLIENTS = 100
INTERNAL_AUD = "hrms-mcp-internal"
INTERNAL_CLIENT = "hrms-assistant"
SETTINGS_KEY = "mcp_oauth"
DEFAULTS = {"who_can_connect": "hr", "registration_open": True}


class OAuthRefused(Exception):
    """A rule said no; `code` is the OAuth error code, the text is for people."""

    def __init__(self, text: str, code: str = "invalid_request", status: int = 400):
        super().__init__(text)
        self.code, self.status = code, status


def now() -> datetime:
    return datetime.utcnow()


REGISTER_LIMIT = "10/hour"


class RegisterLimit:
    """ASGI middleware (2026-12-08 sweep): at most REGISTER_LIMIT app registrations (POST /mcp/register,
    no sign-in) from one address, so nobody fills the pending list alone."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("method") == "POST" \
                and str(scope.get("path", "")).rstrip("/") == "/mcp/register":
            from limits import parse
            from starlette.requests import Request
            from starlette.responses import JSONResponse

            from app.core.rate_limit import client_ip, limiter
            if limiter.enabled and not limiter.limiter.hit(parse(REGISTER_LIMIT), "mcp_register",
                                                           client_ip(Request(scope)) or "?"):
                resp = JSONResponse({"error": "invalid_client_metadata",
                                     "error_description": "Too many app registrations from this address. "
                                                          "Try again in an hour."},
                                    status_code=429, headers={"Retry-After": "3600"})
                return await resp(scope, receive, send)
        await self.app(scope, receive, send)


def _h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _epoch(dt: datetime) -> int:
    return int(dt.replace(tzinfo=timezone.utc).timestamp())


def public_base() -> str:
    return (settings.MCP_PUBLIC_URL or settings.PUBLIC_APP_URL or "http://localhost:8020").strip().rstrip("/")


def resource_url() -> str:
    return public_base() + "/mcp"


# ─────────────────────────────────────────────────────────────── settings, who

def get_settings(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {**DEFAULTS, **(saved if isinstance(saved, dict) else {})}


def put_settings(db: Session, actor: Employee, changes: dict, request=None) -> dict:
    cur = get_settings(db)
    if "who_can_connect" in changes:
        if changes["who_can_connect"] not in ("hr", "everyone"):
            raise OAuthRefused("who_can_connect is 'hr' or 'everyone'", status=422)
        cur["who_can_connect"] = changes["who_can_connect"]
    if "registration_open" in changes:
        cur["registration_open"] = bool(changes["registration_open"])
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    log_action(db, "mcp_settings_changed", actor.id, cur, request=request)
    return cur


def may_connect(db: Session, emp: Employee | None) -> bool:
    if emp is None or not emp.is_active:
        return False
    return get_settings(db)["who_can_connect"] == "everyone" or emp.role == "admin"


# ─────────────────────────────────────────────────────────────── apps (clients)

SAFE_SCHEMES_BLOCKED = {"javascript", "data", "file", "vbscript", "about", "blob"}


def check_redirect(uri: str) -> None:
    """https anywhere, http only to this computer (desktop apps), or an app's own scheme (RFC 8252)."""
    p = urlparse(uri)
    scheme = (p.scheme or "").lower()
    if not scheme or scheme in SAFE_SCHEMES_BLOCKED or p.fragment:
        raise OAuthRefused(f"redirect URI not allowed: {uri}", "invalid_redirect_uri")
    if scheme == "http" and (p.hostname or "") not in ("localhost", "127.0.0.1", "::1"):
        raise OAuthRefused(f"http redirect only to localhost: {uri}", "invalid_redirect_uri")
    if scheme == "https" and not p.hostname:
        raise OAuthRefused(f"redirect URI not allowed: {uri}", "invalid_redirect_uri")


def register(db: Session, info: dict, secret: str | None) -> OAuthClient:
    if not get_settings(db)["registration_open"]:
        raise OAuthRefused("new apps can't register here now; ask HR", "invalid_client_metadata")
    if db.query(OAuthClient).filter_by(status="pending").count() >= MAX_PENDING_CLIENTS:
        raise OAuthRefused("too many apps waiting for HR approval", "invalid_client_metadata")
    uris = [str(u) for u in info.get("redirect_uris") or []]
    if not uris:
        raise OAuthRefused("redirect_uris is required", "invalid_redirect_uri")
    for u in uris:
        check_redirect(u)
    name = (info.get("client_name") or "").strip()[:120] or "Unnamed app"
    row = OAuthClient(id=info["client_id"], name=name, info={k: v for k, v in info.items() if k != "client_secret"},
                      secret_sealed=secretbox.seal(secret), status="pending")
    db.add(row)
    db.commit()
    log_action(db, "mcp_app_registered", None, {"client_id": row.id, "name": name,
                                                  "redirects": [urlparse(u).netloc or urlparse(u).scheme for u in uris]})
    return row


def client_data(db: Session, client_id: str) -> dict | None:
    """The registration as the SDK wants it (with the secret), or None when unknown or blocked."""
    row = db.get(OAuthClient, client_id)
    if row is None or row.status == "blocked":
        return None
    return {**row.info, "client_id": row.id, "client_secret": secretbox.open_(row.secret_sealed)}


def set_client(db: Session, actor: Employee, client_id: str, status: str | None = None,
               allow_write: bool | None = None, request=None) -> OAuthClient:
    row = db.get(OAuthClient, client_id)
    if row is None:
        raise OAuthRefused("app not found", status=404)
    if status is not None:
        if status not in ("approved", "blocked"):
            raise OAuthRefused("status is 'approved' or 'blocked'", status=422)
        row.status, row.decided_by, row.decided_at = status, actor.id, now()
        if status == "blocked":
            _revoke_grants(db, db.query(OAuthGrant).filter_by(client_id=row.id), actor.id, "app_blocked")
    if allow_write is not None:
        row.allow_write = bool(allow_write)
    db.commit()
    log_action(db, "mcp_app_changed", actor.id, {"client_id": row.id, "name": row.name, "status": row.status,
                                                  "allow_write": row.allow_write}, request=request)
    return row


def list_clients(db: Session) -> list[dict]:
    out = []
    for c in db.query(OAuthClient).order_by(OAuthClient.created_at.desc()).all():
        active = db.query(OAuthGrant).filter_by(client_id=c.id, revoked_at=None).count()
        out.append({"id": c.id, "name": c.name, "status": c.status, "allow_write": c.allow_write,
                    "redirect_hosts": sorted({urlparse(u).netloc or urlparse(u).scheme + ":"
                                              for u in c.info.get("redirect_uris") or []}),
                    "client_uri": c.info.get("client_uri"), "created_at": c.created_at, "decided_at": c.decided_at,
                    "last_used_at": c.last_used_at, "connected_people": active})
    return out


# ─────────────────────────────────────────────────────────────── /authorize → consent page

def start_request(db: Session, client_id: str, params: dict) -> str:
    """Keep the /authorize call; the person decides on the HRMS consent page."""
    res = params.get("resource")
    if res and urlparse(res).path.rstrip("/") != "/mcp":
        raise OAuthRefused("resource must be this HRMS's /mcp")
    rid = secrets.token_urlsafe(24)
    db.add(OAuthRequest(id_hash=_h(rid), client_id=client_id, params=params,
                        expires_at=now() + timedelta(minutes=REQUEST_MINUTES)))
    db.commit()
    return f"{public_base()}/oauth/consent?req={rid}"


def _request(db: Session, rid: str) -> OAuthRequest:
    req = db.get(OAuthRequest, _h(rid or ""))
    if req is None:
        raise OAuthRefused("This sign-in link is not valid. Start again from the app.", status=404)
    if req.done_at is not None:
        raise OAuthRefused("This sign-in link was already used. Start again from the app.", status=410)
    if req.expires_at < now():
        raise OAuthRefused("This sign-in link expired. Start again from the app.", status=410)
    return req


def _granted_scopes(client: OAuthClient, asked: list | None) -> list[str]:
    asked = set(asked or SCOPES)
    return [READ] + ([WRITE] if WRITE in asked and client.allow_write else [])


def request_view(db: Session, user: Employee, rid: str) -> dict:
    req = _request(db, rid)
    c = db.get(OAuthClient, req.client_id)
    redirect = urlparse(req.params.get("redirect_uri", ""))
    return {"app": {"id": c.id, "name": c.name, "client_uri": c.info.get("client_uri"), "status": c.status},
            "redirect_host": redirect.netloc or (redirect.scheme + ":"),
            "asked": req.params.get("scopes") or SCOPES,
            "will_get": _granted_scopes(c, req.params.get("scopes")),
            "write_allowed": c.allow_write,
            "may_connect": may_connect(db, user),
            "can_approve_app": may_approve(db, user),
            "expires_at": req.expires_at}


def may_approve(db: Session, user: Employee) -> bool:
    """2026-12-08 sweep: approving a new app is full Group HR's (as HR access)."""
    from app.core.permissions import hr_area_allowed
    from app.services import org_scope
    return user.role == "admin" and hr_area_allowed(user, "hr_roles") and org_scope.is_group_hr(db, user)


def allow(db: Session, user: Employee, rid: str, approve_app: bool = False, request=None) -> str:
    from mcp.server.auth.provider import construct_redirect_uri
    req = _request(db, rid)
    c = db.get(OAuthClient, req.client_id)
    if c.status == "blocked":
        raise OAuthRefused("HR blocked this app.", status=403)
    if not may_connect(db, user):
        raise OAuthRefused("Only HR can connect AI apps here.", status=403)
    if c.status == "pending":
        if not (approve_app and may_approve(db, user)):
            raise OAuthRefused("HR has to approve this app first.", status=409)
        c.status, c.decided_by, c.decided_at = "approved", user.id, now()
        log_action(db, "mcp_app_changed", user.id, {"client_id": c.id, "name": c.name, "status": "approved",
                                                     "allow_write": c.allow_write, "on": "consent"}, request=request)
    scopes = _granted_scopes(c, req.params.get("scopes"))
    _revoke_grants(db, db.query(OAuthGrant).filter_by(client_id=c.id, employee_id=user.id, revoked_at=None),
                   user.id, "replaced")
    grant = OAuthGrant(client_id=c.id, employee_id=user.id, scopes=scopes, last_used_at=now())
    db.add(grant)
    db.flush()
    code = secrets.token_urlsafe(32)
    p = req.params
    db.add(OAuthToken(token_hash=_h(code), kind="code", grant_id=grant.id,
                      data={"challenge": p["code_challenge"], "redirect_uri": p["redirect_uri"],
                            "explicit": p.get("redirect_uri_provided_explicitly", True), "resource": p.get("resource")},
                      expires_at=now() + timedelta(seconds=CODE_SECONDS)))
    req.done_at = now()
    db.commit()
    log_action(db, "mcp_app_allowed", user.id, {"client_id": c.id, "name": c.name, "scopes": scopes,
                                                 "grant_id": grant.id}, request=request)
    return construct_redirect_uri(p["redirect_uri"], code=code, state=p.get("state"))


def deny(db: Session, user: Employee, rid: str, request=None) -> str:
    from mcp.server.auth.provider import construct_redirect_uri
    req = _request(db, rid)
    req.done_at = now()
    db.commit()
    log_action(db, "mcp_app_denied", user.id, {"client_id": req.client_id}, request=request)
    return construct_redirect_uri(req.params["redirect_uri"], error="access_denied",
                                  error_description="The person said no", state=req.params.get("state"))


# ─────────────────────────────────────────────────────────────── codes and tokens

def _revoke_grants(db: Session, query, by: int | None, reason: str) -> int:
    n = 0
    for g in query.filter(OAuthGrant.revoked_at.is_(None)).all():
        g.revoked_at, g.revoked_by, g.revoke_reason = now(), by, reason
        n += 1
    return n


def _live_grant(db: Session, grant_id: int, client_id: str | None = None) -> OAuthGrant | None:
    g = db.get(OAuthGrant, grant_id)
    if g is None or g.revoked_at is not None or (client_id and g.client_id != client_id):
        return None
    return g


def load_code(db: Session, client_id: str, code: str) -> dict | None:
    row = db.get(OAuthToken, _h(code or ""))
    if row is None or row.kind != "code":
        return None
    g = _live_grant(db, row.grant_id, client_id)
    if g is None:
        return None
    if row.used_at is not None:                                   # a code used twice: someone copied it
        _revoke_grants(db, db.query(OAuthGrant).filter_by(id=g.id), None, "code_reused")
        db.commit()
        log_action(db, "mcp_token_reuse", g.employee_id, {"client_id": client_id, "kind": "code", "grant_id": g.id},
                   status="failure")
        return None
    d = row.data
    return {"code": code, "scopes": g.scopes, "expires_at": float(_epoch(row.expires_at)), "client_id": client_id,
            "code_challenge": d["challenge"], "redirect_uri": d["redirect_uri"],
            "redirect_uri_provided_explicitly": d.get("explicit", True), "resource": d.get("resource"),
            "subject": str(g.employee_id)}


def _issue(db: Session, g: OAuthGrant, resource: str | None) -> dict:
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(40)
    data = {"scopes": g.scopes, "resource": resource or resource_url()}
    db.add(OAuthToken(token_hash=_h(access), kind="access", grant_id=g.id, data=data,
                      expires_at=now() + timedelta(seconds=ACCESS_SECONDS)))
    db.add(OAuthToken(token_hash=_h(refresh), kind="refresh", grant_id=g.id, data=data,
                      expires_at=now() + timedelta(days=REFRESH_DAYS)))
    g.last_used_at = now()
    db.commit()
    return {"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_SECONDS,
            "scope": " ".join(g.scopes), "refresh_token": refresh}


def exchange_code(db: Session, client_id: str, code: str) -> dict:
    row = db.get(OAuthToken, _h(code))
    g = _live_grant(db, row.grant_id, client_id) if row else None
    if row is None or g is None or row.used_at is not None or row.expires_at < now():
        raise OAuthRefused("authorization code is not valid", "invalid_grant")
    row.used_at = now()
    out = _issue(db, g, row.data.get("resource"))
    log_action(db, "mcp_token_issued", g.employee_id, {"client_id": client_id, "grant_id": g.id, "via": "code"})
    return out


def load_refresh(db: Session, client_id: str, token: str) -> dict | None:
    row = db.get(OAuthToken, _h(token or ""))
    if row is None or row.kind != "refresh":
        return None
    g = _live_grant(db, row.grant_id, client_id)
    if g is None:
        return None
    if row.used_at is not None:                                   # an old refresh token again: stolen copy
        _revoke_grants(db, db.query(OAuthGrant).filter_by(id=g.id), None, "refresh_reused")
        db.commit()
        log_action(db, "mcp_token_reuse", g.employee_id, {"client_id": client_id, "kind": "refresh",
                                                          "grant_id": g.id}, status="failure")
        return None
    if row.expires_at < now() or (g.last_used_at and g.last_used_at < now() - timedelta(days=IDLE_DAYS)):
        _revoke_grants(db, db.query(OAuthGrant).filter_by(id=g.id), None, "expired")
        db.commit()
        return None
    return {"token": token, "client_id": client_id, "scopes": g.scopes, "expires_at": _epoch(row.expires_at),
            "resource": row.data.get("resource"), "subject": str(g.employee_id)}


def exchange_refresh(db: Session, client_id: str, token: str, scopes: list[str] | None) -> dict:
    row = db.get(OAuthToken, _h(token))
    g = _live_grant(db, row.grant_id, client_id) if row else None
    if row is None or g is None or row.used_at is not None:
        raise OAuthRefused("refresh token is not valid", "invalid_grant")
    if scopes and not set(scopes) <= set(g.scopes):
        raise OAuthRefused("more scopes than were allowed", "invalid_scope")
    row.used_at = now()
    return _issue(db, g, row.data.get("resource"))


def revoke(db: Session, token: str) -> None:
    """RFC 7009: an app gives back a token: its whole grant ends."""
    row = db.get(OAuthToken, _h(token or ""))
    if row is not None:
        g = db.get(OAuthGrant, row.grant_id)
        if g is not None and g.revoked_at is None:
            _revoke_grants(db, db.query(OAuthGrant).filter_by(id=g.id), g.employee_id, "app_signed_out")
            db.commit()
            log_action(db, "mcp_app_disconnected", g.employee_id, {"client_id": g.client_id, "grant_id": g.id,
                                                                    "by": "app"})


# ─────────────────────────────────────────────────────────────── on every /mcp request

def internal_token(employee_id: int, sid: str | int | None = None, minutes: int = 10) -> str:
    """The AI Assistant's own /mcp token; the HR API refuses it (its audience)."""
    claims = {"sub": str(employee_id), "aud": INTERNAL_AUD}
    if sid:
        claims["sid"] = str(sid)
    return create_access_token(claims, timedelta(minutes=minutes))


def hr_token(employee_id: int, sid: str | None = None, client_id: str | None = None) -> str:
    """A 5-minute HR API token for one tool call, as that person."""
    claims = {"sub": str(employee_id), "via": "mcp"}
    if sid:
        claims["sid"] = sid
    if client_id:
        claims["mcp_client"] = client_id
    return create_access_token(claims, timedelta(minutes=5))


def verify(db: Session, token: str) -> dict | None:
    """{client_id, employee_id, scopes, expires_at, resource, sid} for a usable token, else None."""
    if token.count(".") == 2:
        try:
            p = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM], audience=INTERNAL_AUD)
        except JWTError:
            return None
        if p.get("aud") != INTERNAL_AUD or not p.get("sub"):      # belt and braces: the audience is checked above too
            return None
        return {"client_id": INTERNAL_CLIENT, "employee_id": int(p["sub"]), "scopes": list(SCOPES),
                "expires_at": int(p["exp"]), "resource": resource_url(), "sid": p.get("sid")}
    row = db.get(OAuthToken, _h(token))
    if row is None or row.kind != "access" or row.expires_at < now():
        return None
    g = _live_grant(db, row.grant_id)
    c = db.get(OAuthClient, g.client_id) if g else None
    if g is None or c is None or c.status != "approved":
        return None
    emp = db.get(Employee, g.employee_id)
    if not may_connect(db, emp):
        return None
    if g.last_used_at is None or g.last_used_at < now() - timedelta(seconds=60):
        g.last_used_at = c.last_used_at = now()
        db.commit()
    scopes = [s for s in row.data.get("scopes", []) if s != WRITE or c.allow_write]
    return {"client_id": c.id, "employee_id": g.employee_id, "scopes": scopes, "expires_at": _epoch(row.expires_at),
            "resource": row.data.get("resource"), "sid": None, "app_name": c.name}


# ─────────────────────────────────────────────────────────────── connected apps

def grants_of(db: Session, employee_id: int | None = None) -> list[dict]:
    q = db.query(OAuthGrant, OAuthClient).join(OAuthClient, OAuthClient.id == OAuthGrant.client_id) \
          .filter(OAuthGrant.revoked_at.is_(None))
    if employee_id is not None:
        q = q.filter(OAuthGrant.employee_id == employee_id)
    out = []
    for g, c in q.order_by(OAuthGrant.created_at.desc()).all():
        emp = db.get(Employee, g.employee_id)
        out.append({"id": g.id, "app": {"id": c.id, "name": c.name, "status": c.status},
                    "employee": {"id": g.employee_id, "name": emp.name if emp else None},
                    "scopes": [s for s in g.scopes if s != WRITE or c.allow_write],
                    "created_at": g.created_at, "last_used_at": g.last_used_at})
    return out


def disconnect(db: Session, actor: Employee, grant_id: int, request=None) -> None:
    g = db.get(OAuthGrant, grant_id)
    if g is None or g.revoked_at is not None or (g.employee_id != actor.id and actor.role != "admin"):
        raise OAuthRefused("connected app not found", status=404)
    _revoke_grants(db, db.query(OAuthGrant).filter_by(id=g.id), actor.id, "disconnected")
    db.commit()
    log_action(db, "mcp_app_disconnected", actor.id, {"client_id": g.client_id, "grant_id": g.id,
                                                       "employee_id": g.employee_id}, request=request)


def disconnect_all(db: Session, actor: Employee, request=None) -> int:
    n = _revoke_grants(db, db.query(OAuthGrant), actor.id, "all_disconnected")
    db.commit()
    log_action(db, "mcp_all_disconnected", actor.id, {"grants": n}, request=request)
    return n
