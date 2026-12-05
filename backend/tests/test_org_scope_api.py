"""Phase 6 A over HTTP: an HR Head limited to one entity sees only its people,
on every route; Group HR sees everyone.

    HR_API_URL=http://localhost:8031 pytest tests/test_org_scope_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_org_scope_api.py

Makes a UAE entity with a site, a UAE HR Head and a UAE worker; the demo staff
(Alice, Bob) stay in the default India entity.
"""
import re
import uuid
from datetime import date

import pytest
from fastapi.routing import APIRoute

from conftest import auth, do_login, unique_name

try:
    import app.main as app_main
except Exception:  # pragma: no cover
    app_main = None


@pytest.fixture(scope="module")
def uae(client, admin_token):
    tag = uuid.uuid4().hex[:6]
    e = client.post("/api/org/entities", headers=auth(admin_token), json={"name": f"QA FZE {tag}", "country": "AE"})
    assert e.status_code == 201, e.text
    ent = e.json()
    site = client.post("/api/locations", headers=auth(admin_token), json={
        "name": unique_name("Jebel Ali"), "timezone": "Asia/Dubai", "entity_id": ent["id"]})
    assert site.status_code == 201, site.text
    made = []

    def person(role, name):
        body = {"name": f"{name} {tag}", "email": f"{name.lower()}.{tag}@company.com", "password": "Welcome@123",
                "role": role, "designation": role, "location_id": site.json()["id"]}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return {**r.json(), "password": body["password"]}
    hr, worker = person("admin", "Layla"), person("employee", "Omar")
    r = client.put(f"/api/org/hr-access/{hr['id']}", headers=auth(admin_token),
                   json={"scopes": [{"entity_id": ent["id"]}]})
    assert r.status_code == 200 and not r.json()["group_hr"], r.text
    hr["token"] = do_login(client, (hr["email"], hr["password"]))["access_token"]
    yield {"entity": ent, "site": site.json(), "hr": hr, "worker": worker}
    client.put(f"/api/org/hr-access/{hr['id']}", headers=auth(admin_token), json={"scopes": []})
    for eid in made:
        if client.delete(f"/api/employees/{eid}", headers=auth(admin_token)).status_code != 204:
            client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})
    client.put(f"/api/locations/{site.json()['id']}", headers=auth(admin_token), json={"is_active": False})
    client.put(f"/api/org/entities/{ent['id']}", headers=auth(admin_token), json={"is_active": False})


def _check_scope(client, admin_token, uae, alice_id):
    t = auth(uae["hr"]["token"])
    ids = {e["id"] for e in client.get("/api/employees", headers=t).json()}
    assert ids == {uae["hr"]["id"], uae["worker"]["id"]}
    assert {e["id"] for e in client.get("/api/employees", headers=auth(admin_token)).json()} >= ids | {alice_id}
    assert client.get(f"/api/employees/{alice_id}", headers=t).status_code == 404
    assert [l["name"] for l in client.get("/api/locations", headers=t).json()] == [uae["site"]["name"]]
    assert [e["name"] for e in client.get("/api/org/entities", headers=t).json()] == [uae["entity"]["name"]]
    scope = client.get("/api/org/scope", headers=t).json()
    assert not scope["group_hr"] and scope["label"] == uae["entity"]["name"]
    # Writes for someone outside: refused
    day = date.today().isoformat()
    r = client.post("/api/attendance/log", headers=t, json={"employee_id": alice_id, "date": day,
                                                            "login_time": f"{day}T09:00:00"})
    assert r.status_code in (403, 404), r.text
    # The organisation is Group HR's
    assert client.post("/api/org/entities", headers=t, json={"name": "Sneaky", "country": "SA"}).status_code == 403
    assert client.get("/api/org/hr-access", headers=t).status_code == 403
    # A worker of their entity: fine, and shown in AED
    w = client.get(f"/api/employees/{uae['worker']['id']}", headers=t).json()
    assert w["currency"] == "AED" and w["entity_id"] == uae["entity"]["id"]
    # Daily punches list: no India staff
    rows = client.get(f"/api/attendance/daily-punches?date={day}", headers=t).json()["punches"]
    assert alice_id not in {r["employee_id"] for r in rows}


def test_a_uae_hr_head_sees_only_the_uae(client, admin_token, uae, alice_id):
    _check_scope(client, admin_token, uae, alice_id)


@pytest.mark.hr_only
def test_scoped_hr_in_the_hr_only_portal(client, admin_token, uae, admin_id):
    t = auth(uae["hr"]["token"])
    ids = {e["id"] for e in client.get("/api/employees", headers=t).json()}
    assert ids == {uae["hr"]["id"], uae["worker"]["id"]} and admin_id not in ids


def _employee_routes():
    if app_main is None:
        return []
    out = []
    for inc in app_main.app.routes:
        if type(inc).__name__ != "_IncludedRouter":
            continue
        for r in inc.original_router.routes:
            if isinstance(r, APIRoute) and "GET" in r.methods and re.search(r"\{employee_id\}", r.path):
                out.append("/api" + r.path)
    return sorted(set(out))


@pytest.mark.skipif(not _employee_routes(), reason="the backend code is needed to list its routes")
def test_no_route_shows_an_out_of_scope_employee(client, uae, alice_id):
    """Every GET route with an employee id, asked about Alice (India) by the UAE HR."""
    t = auth(uae["hr"]["token"])
    leaks = []
    for path in _employee_routes():
        url = path.replace("{employee_id}", str(alice_id))
        url = re.sub(r"\{[^}]+\}", "1", url)
        sep = "&" if "?" in url else "?"
        r = client.get(f"{url}{sep}month=11&year=2026&date={date.today()}", headers=t)
        if r.status_code == 200 and r.content not in (b"[]", b"{}", b"null"):
            body = r.json()
            empty = (isinstance(body, list) and not body) or (isinstance(body, dict) and not any(body.values()))
            if not empty:
                leaks.append(f"{path} -> 200 {str(body)[:120]}")
    assert not leaks, "the UAE HR Head read India data:\n" + "\n".join(leaks)
