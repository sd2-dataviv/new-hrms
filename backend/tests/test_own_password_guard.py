"""A settings key / token must not be the signed-in person's own sign-in password (2026-11-21).

Chrome filled an HR Head's saved sign-in password into the face model's "API key" field (a password-type
input); each "Save & test" stored it and the model refused every call ("wrong X-API-Key"). The pages now
ask the browser not to fill those fields (autocomplete="new-password"), and the API refuses the value.

Roadmap 57: the servers' keys are the system root's (System Console -> Settings): HR gets 403, and the
root's own password is refused the same way.

    pytest tests/test_own_password_guard.py -v
"""
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.security import hash_password
from app.routers import ai_settings as ai_router
from app.routers import devices as devices_router
from app.routers import face as face_router
from app.routers import messaging as messaging_router
from app.services import face_model, login_security
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

MINE = "Sahil-Gate-2026"


@pytest.fixture
def hr(db):  # noqa: F811
    person = make_employee(db, "HR", role="admin")
    person.hashed_password = hash_password(MINE)
    db.commit()
    return person


@pytest.fixture
def client(db, hr):  # noqa: F811
    api = FastAPI()
    for r in (face_router.router, devices_router.router, messaging_router.router, ai_router.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    for dep in (require_admin, get_current_user, devices_router._group_hr, messaging_router._group_hr):
        api.dependency_overrides[dep] = lambda: hr
    return TestClient(api)


@pytest.fixture
def root_client(db):  # noqa: F811
    from app.models.system_user import SystemUser
    from app.routers import system_settings
    from app.services import system_root
    root = SystemUser(name="Root", email="root@example.test", hashed_password=hash_password(MINE), is_active=True,
                      created_at=datetime.utcnow())
    db.add(root)
    db.commit()
    api = FastAPI()
    api.include_router(system_settings.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[system_root.current] = lambda: root
    return TestClient(api)


def test_the_helper_names_the_field_and_skips_empty_values(hr):
    login_security.not_own_password(hr, {"model's API key": None, "token": ""})            # nothing typed: fine
    login_security.not_own_password(hr, {"model's API key": "a-real-model-key-123456"})    # another value: fine
    with pytest.raises(Exception) as err:
        login_security.not_own_password(hr, {"model's API key": f" {MINE} "})
    assert err.value.status_code == 422 and "own sign-in password, not the model's API key" in err.value.detail


def test_face_model_key_refused_and_not_saved(client, root_client, db, monkeypatch):  # noqa: F811
    from app.models.device import FaceServer
    from app.services import secretbox
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"status": "ok"})
    s = FaceServer(name="Central", url="https://model.example", secret_enc=secretbox.seal("x"), location_ids=[],
                   is_default=True, api_key_enc=secretbox.seal("the-real-key-abcdef"))
    db.add(s); db.commit()
    assert client.put(f"/api/devices/servers/{s.id}", json={"api_key": "a-new-model-key-999"}).status_code == 403
    r = root_client.put(f"/api/system/settings/face-servers/{s.id}", json={"api_key": MINE})
    assert r.status_code == 422 and "browser may have filled it in" in r.json()["detail"]
    assert face_model.get_config(db)["api_key"] == "the-real-key-abcdef"          # the old key is kept
    ok = root_client.put(f"/api/system/settings/face-servers/{s.id}", json={"api_key": "a-new-model-key-999"})
    db.expire_all()
    assert ok.status_code == 200 and face_model.get_config(db)["api_key"] == "a-new-model-key-999"


def test_messaging_tokens_refused(client, root_client):
    for field in ("meta_token", "twilio_token", "android_password", "india_key"):
        assert client.put("/api/messaging/settings", json={field: "another-token-12345"}).status_code == 403, field
        r = root_client.put("/api/system/settings/messaging", json={field: MINE})
        assert r.status_code == 422 and "own sign-in password" in r.json()["detail"], field


def test_ai_key_and_face_server_key_refused(client, root_client):
    assert client.put("/api/ai/settings", json={"api_key": "another-key-12345"}).status_code == 403
    assert root_client.put("/api/system/settings/ai", json={"api_key": MINE}).status_code == 422
    r = root_client.post("/api/system/settings/face-servers",
                         json={"name": "Plant 2", "url": "https://plant2.example", "api_key": MINE})
    assert r.status_code == 422 and "model's API key" in r.json()["detail"]
