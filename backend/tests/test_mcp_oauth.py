"""AI-3: OAuth 2.1 for outside AI apps on /mcp (app/mcp/auth.py, services/mcp_oauth.py, routers/oauth.py)."""
import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.dependencies import get_current_user
from app.core.security import decode_token
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.oauth import OAuthGrant
from app.services import mcp_oauth as svc

pytestmark = pytest.mark.unit

REDIRECT = "http://localhost:3333/callback"
RESOURCE = svc.resource_url()


@pytest.fixture
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    from app.mcp import auth
    monkeypatch.setattr(auth, "SessionLocal", Session)
    db = Session()
    hr = Employee(name="HR Head", email="hr@x.in", role="admin", is_active=True, hashed_password="x")
    worker = Employee(name="Worker", email="w@x.in", role="employee", is_active=True, hashed_password="x")
    db.add_all([hr, worker])
    db.commit()
    from app.main import app
    from app.core.rate_limit import limiter
    limiter.reset()                                       # 2026-12-08: registrations are limited per address
    who = {"user": hr}

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: Session().get(Employee, who["user"].id)
    client = TestClient(app, follow_redirects=False)
    yield {"c": client, "db": db, "hr": hr, "worker": worker, "who": who, "Session": Session}
    app.dependency_overrides.clear()
    db.close()
    engine.dispose()


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def register(c, redirect=REDIRECT, name="Test AI app"):
    return c.post("/mcp/register", json={"client_name": name, "redirect_uris": [redirect],
                                         "token_endpoint_auth_method": "none",
                                         "grant_types": ["authorization_code", "refresh_token"]})


def start(c, client_id, scope="mcp:read mcp:write"):
    verifier, challenge = pkce()
    r = c.get("/mcp/authorize", params={"response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT,
                                        "code_challenge": challenge, "code_challenge_method": "S256",
                                        "state": "st8", "scope": scope, "resource": RESOURCE})
    assert r.status_code == 302, r.text
    rid = parse_qs(urlparse(r.headers["location"]).query)["req"][0]
    return rid, verifier


def code_from(redirect):
    q = parse_qs(urlparse(redirect).query)
    assert q["state"] == ["st8"]
    return q["code"][0]


def token(c, client_id, **form):
    return c.post("/mcp/token", data={"client_id": client_id, **form})


def connect(e, approve=True, scope="mcp:read mcp:write"):
    """register → authorize → Allow (as HR, approving the app) → tokens"""
    c = e["c"]
    cid = register(c).json()["client_id"]
    rid, verifier = start(c, cid, scope)
    red = c.post(f"/api/oauth/requests/{rid}/allow", json={"approve_app": approve}).json()["redirect"]
    tok = token(c, cid, grant_type="authorization_code", code=code_from(red), redirect_uri=REDIRECT,
                code_verifier=verifier).json()
    return cid, tok


def test_discovery_and_the_401_that_starts_it():
    from app.main import app
    c = TestClient(app)
    pr = c.get("/.well-known/oauth-protected-resource/mcp").json()
    assert pr["resource"] == RESOURCE and pr["scopes_supported"] == ["mcp:read", "mcp:write"]
    md = c.get("/.well-known/oauth-authorization-server/mcp").json()
    assert md["code_challenge_methods_supported"] == ["S256"] and md["registration_endpoint"].endswith("/mcp/register")
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
               headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401 and "oauth-protected-resource/mcp" in r.headers["www-authenticate"]


def test_the_whole_flow_read_only_by_default(env):
    c = env["c"]
    cid = register(c).json()["client_id"]
    rid, verifier = start(c, cid)
    view = c.get(f"/api/oauth/requests/{rid}").json()
    assert view["app"]["status"] == "pending" and view["can_approve_app"] and view["will_get"] == ["mcp:read"]
    assert view["redirect_host"] == "localhost:3333"
    assert c.post(f"/api/oauth/requests/{rid}/allow", json={}).status_code == 409      # HR must approve the app
    red = c.post(f"/api/oauth/requests/{rid}/allow", json={"approve_app": True}).json()["redirect"]
    assert red.startswith(REDIRECT)
    assert c.post(f"/api/oauth/requests/{rid}/allow", json={"approve_app": True}).status_code == 410  # once
    code = code_from(red)
    assert token(c, cid, grant_type="authorization_code", code=code, redirect_uri=REDIRECT,
                 code_verifier="wrong" * 10).json()["error"] == "invalid_grant"            # PKCE
    tok = token(c, cid, grant_type="authorization_code", code=code, redirect_uri=REDIRECT, code_verifier=verifier).json()
    assert tok["token_type"].lower() == "bearer" and tok["scope"] == "mcp:read" and tok["expires_in"] == 3600
    who = svc.verify(env["Session"](), tok["access_token"])
    assert who["employee_id"] == env["hr"].id and who["scopes"] == ["mcp:read"]
    actions = {a.action for a in env["Session"]().query(AuditLog).all()}
    assert {"mcp_app_registered", "mcp_app_changed", "mcp_app_allowed", "mcp_token_issued"} <= actions


def test_a_code_used_twice_ends_the_grant(env):
    c = env["c"]
    cid = register(c).json()["client_id"]
    rid, verifier = start(c, cid)
    code = code_from(c.post(f"/api/oauth/requests/{rid}/allow", json={"approve_app": True}).json()["redirect"])
    form = dict(grant_type="authorization_code", code=code, redirect_uri=REDIRECT, code_verifier=verifier)
    first = token(c, cid, **form).json()
    assert token(c, cid, **form).status_code == 401
    assert svc.verify(env["Session"](), first["access_token"]) is None


def test_refresh_rotates_and_an_old_one_again_ends_it(env):
    c = env["c"]
    cid, tok = connect(env)
    new = token(c, cid, grant_type="refresh_token", refresh_token=tok["refresh_token"]).json()
    assert new["access_token"] != tok["access_token"] and new["refresh_token"] != tok["refresh_token"]
    assert svc.verify(env["Session"](), new["access_token"])
    assert token(c, cid, grant_type="refresh_token", refresh_token=tok["refresh_token"]).status_code == 401
    assert svc.verify(env["Session"](), new["access_token"]) is None                      # stolen copy: all gone


def test_who_may_connect(env):
    c, e = env["c"], env
    cid = register(c).json()["client_id"]
    rid, _ = start(c, cid)
    e["who"]["user"] = e["worker"]
    assert c.post(f"/api/oauth/requests/{rid}/allow", json={"approve_app": True}).status_code == 403
    db = e["Session"]()
    svc.put_settings(db, db.get(Employee, e["hr"].id), {"who_can_connect": "everyone"})
    assert c.post(f"/api/oauth/requests/{rid}/allow", json={"approve_app": True}).status_code == 409  # still HR's app
    assert c.get("/api/oauth/apps").status_code == 403


def test_changes_only_when_hr_allows_them_for_the_app(env):
    c = env["c"]
    cid, tok = connect(env)
    assert tok["scope"] == "mcp:read"
    assert c.put(f"/api/oauth/apps/{cid}", json={"allow_write": True}).status_code == 200
    rid, verifier = start(c, cid)
    red = c.post(f"/api/oauth/requests/{rid}/allow", json={}).json()["redirect"]
    tok2 = token(c, cid, grant_type="authorization_code", code=code_from(red), redirect_uri=REDIRECT,
                 code_verifier=verifier).json()
    assert tok2["scope"] == "mcp:read mcp:write"
    assert svc.verify(env["Session"](), tok["access_token"]) is None                      # the old grant was replaced
    c.put(f"/api/oauth/apps/{cid}", json={"allow_write": False})
    assert svc.verify(env["Session"](), tok2["access_token"])["scopes"] == ["mcp:read"]


def test_blocking_an_app_ends_everything(env):
    c = env["c"]
    cid, tok = connect(env)
    assert c.put(f"/api/oauth/apps/{cid}", json={"status": "blocked"}).status_code == 200
    assert svc.verify(env["Session"](), tok["access_token"]) is None
    assert token(c, cid, grant_type="refresh_token", refresh_token=tok["refresh_token"]).status_code in (400, 401)


def test_redirects_and_registration_rules(env):
    c = env["c"]
    assert register(c, "http://evil.example/cb").status_code == 400
    assert register(c, "javascript:alert(1)").status_code == 400
    assert register(c, "https://claude.ai/api/mcp/auth_callback").status_code == 201
    assert register(c, "cursor://anysphere.cursor-mcp/oauth/callback").status_code == 201
    db = env["Session"]()
    svc.put_settings(db, db.get(Employee, env["hr"].id), {"registration_open": False})
    assert register(c).status_code == 400


def test_connected_apps_and_disconnect(env):
    c, e = env["c"], env
    cid, tok = connect(env)
    mine = c.get("/api/oauth/connected").json()
    assert [a["app"]["id"] for a in mine["apps"]] == [cid] and mine["mcp_url"] == RESOURCE
    gid = mine["apps"][0]["id"]
    e["who"]["user"] = e["worker"]
    assert c.delete(f"/api/oauth/connected/{gid}").status_code == 404                     # not theirs
    e["who"]["user"] = e["hr"]
    assert c.delete(f"/api/oauth/connected/{gid}").status_code == 200
    assert svc.verify(env["Session"](), tok["access_token"]) is None
    assert c.get("/api/oauth/connected").json()["apps"] == []


def test_the_app_can_give_its_token_back(env):
    c = env["c"]
    cid, tok = connect(env)
    r = c.post("/mcp/revoke", data={"client_id": cid, "client_secret": "", "token": tok["refresh_token"]})
    assert r.status_code == 200, r.text
    assert svc.verify(env["Session"](), tok["access_token"]) is None
    assert env["Session"]().query(OAuthGrant).one().revoke_reason == "app_signed_out"


def test_tokens_inside_the_hrms(env):
    db = env["Session"]()
    inner = svc.internal_token(env["hr"].id, sid="42")
    assert svc.verify(db, inner)["client_id"] == svc.INTERNAL_CLIENT
    with pytest.raises(Exception):
        decode_token(inner)                                       # the HR API refuses the /mcp token
    from app.core.security import create_access_token
    assert svc.verify(db, create_access_token({"sub": str(env["hr"].id)})) is None   # a sign-in token is no /mcp token
    hr = decode_token(svc.hr_token(env["hr"].id, "42", "app1"))
    assert hr["sub"] == str(env["hr"].id) and hr["sid"] == "42" and hr["mcp_client"] == "app1"


def test_the_guard():
    from types import SimpleNamespace as NS
    from app.mcp.auth import may_use
    worker, hr = NS(role="employee", id=2), NS(role="admin", id=1)
    app_read = {"scopes": ["mcp:read"], "internal": False}
    app_write = {"scopes": ["mcp:read", "mcp:write"], "internal": False}
    inner = {"scopes": ["mcp:read", "mcp:write"], "internal": True}
    assert may_use(inner, hr, "delete_employee", "blocked")
    assert may_use(app_write, hr, "delete_employee", "blocked")
    assert may_use(app_read, hr, "create_employee", "write")
    assert may_use(app_write, hr, "create_employee", "write") is None
    assert may_use(app_read, worker, "list_employees", "read")                             # not for their role
    assert may_use(app_read, worker, "get_my_attendance", "read") is None
    assert may_use(inner, worker, "list_employees", "read") is None                       # the assistant filters itself
