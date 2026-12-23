"""AI settings over HTTP against the running stack and its real Ollama server.

    HR_API_URL=http://localhost:8031 pytest tests/test_ai_settings_api.py

Pins a model and puts Auto back afterwards, so the stack is left as found. Roadmap 57: the server and its
models are the system root's (System Console -> Settings); HR sees the state.
"""
import pytest

from conftest import auth, root_auth

ROOT = "/api/system/settings/ai"


@pytest.fixture
def restore_auto(client):
    yield
    client.put(ROOT, headers=root_auth(), json={"model": ""})


def test_hr_sees_the_state_not_the_server(client, admin_token):
    v = client.get("/api/ai/settings", headers=auth(admin_token)).json()
    assert v["managed"] and "url" not in v and "models" not in v and "api_key_hint" not in v
    r = client.put("/api/ai/settings", headers=auth(admin_token), json={"model": ""})
    assert r.status_code == 403 and "system admin" in r.json()["detail"]


def test_root_sees_the_server_and_its_usable_models(client):
    r = client.get(f"{ROOT}?refresh=true", headers=root_auth())
    assert r.status_code == 200
    v = r.json()
    assert v["url"].startswith("http") and v["error"] is None, v.get("error")
    usable = [m for m in v["models"] if m["usable"]]
    assert usable and v["active"]["model"] in {m["name"] for m in usable}
    assert all("tools" in m["capabilities"] for m in usable)
    if v["pinned_model"] == "" and not v.get("env_model"):
        assert v["active"]["auto"] and v["active"]["model"] == max(usable, key=lambda m: m["params_b"])["name"]
    elif v["pinned_model"] == "":           # the test stack sets OLLAMA_MODEL (a light, fast model)
        assert v["active"]["model"] == v["env_model"] and v["active"]["source"] == "env"


@pytest.mark.parametrize("method, path", [("get", "/api/ai/settings"), ("put", "/api/ai/settings"),
                                          ("post", "/api/ai/test")])
def test_only_hr_can_change_it(client, alice_token, method, path):
    kwargs = {"json": {"model": ""}} if method == "put" else {}
    assert getattr(client, method)(path, headers=auth(alice_token), **kwargs).status_code == 403


def test_only_hr_sees_which_model_answers(client, alice_token, admin_token):
    r = client.get("/api/ai/model", headers=auth(alice_token)).json()        # 52: the model and server are HR's
    assert r["available"] and not {"model", "auto", "error"} & set(r)
    assert client.get("/api/ai/model", headers=auth(admin_token)).json()["model"]


def test_pin_a_model_then_back_to_auto(client, admin_token, restore_auto):
    h = root_auth()
    v = client.get(ROOT, headers=h).json()
    usable = [m["name"] for m in v["models"] if m["usable"]]
    smallest = usable[-1]
    r = client.put(ROOT, headers=h, json={"model": smallest})
    assert r.status_code == 200 and r.json()["active"] == {**r.json()["active"], "model": smallest, "auto": False}

    bad = [m["name"] for m in v["models"] if not m["usable"]]
    if bad:
        r = client.put(ROOT, headers=h, json={"model": bad[0]})
        assert r.status_code == 400 and "can't chat with tools" in r.json()["detail"]
    r = client.put(ROOT, headers=h, json={"model": "no-such-model:1b"})
    assert r.status_code == 400 and "not on the AI server" in r.json()["detail"]
    assert client.put(ROOT, headers=h, json={"url": "ftp://nope"}).status_code == 400
    assert client.get("/api/system/audit", headers=h).status_code == 200


def test_connection_test_answers(client, admin_token):
    r = client.post("/api/ai/test", headers=auth(admin_token), timeout=180.0).json()
    assert r["ok"], r
    assert r["model"] and r["seconds"] >= 0
