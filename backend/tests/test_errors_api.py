"""Phase 10 A over HTTP: the error format, request ids, Idempotency-Key and edit
conflicts (If-Match) on the real API.

    HR_API_URL=http://localhost:8031 pytest tests/test_errors_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_errors_api.py
"""
import uuid

import pytest

from conftest import auth

TAG = uuid.uuid4().hex[:6]


def test_errors_are_problem_details(client, admin_token):
    h = auth(admin_token)
    r = client.get("/api/employees/99999999", headers=h)
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")
    b = r.json()
    assert b["detail"] == "Employee not found" and b["code"] == "not_found" and b["request_id"] == r.headers["x-request-id"]
    bad = client.post("/api/shopfloor/skills", headers=h, json={"name": "x"})          # too short
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "name"
    assert isinstance(bad.json()["detail"], list)                                       # the old shape stays
    assert client.get("/api/auth/me").json()["code"] in ("unauthenticated", "session_expired")
    mine = client.get("/api/employees/99999999", headers={**h, "X-Request-ID": f"qa-{TAG}-trace"})
    assert mine.headers["x-request-id"] == f"qa-{TAG}-trace" and mine.json()["request_id"] == f"qa-{TAG}-trace"


def test_a_retried_create_happens_once(client, admin_token):
    h = auth(admin_token)
    key = {"Idempotency-Key": str(uuid.uuid4())}
    body = {"name": f"Idem skill {TAG}"}
    a = client.post("/api/shopfloor/skills", headers={**h, **key}, json=body)
    b = client.post("/api/shopfloor/skills", headers={**h, **key}, json=body)            # the network retried
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"], b.text
    assert b.headers.get("idempotency-replayed") == "true"
    names = [s["name"] for s in client.get("/api/shopfloor/skills", headers=h).json()["skills"]]
    assert names.count(f"Idem skill {TAG}") == 1
    again = client.post("/api/shopfloor/skills", headers=h, json=body)                   # a new attempt: no key
    assert again.status_code == 409                                                      # the real duplicate rule
    other = client.post("/api/shopfloor/skills", headers={**h, **key}, json={"name": f"Other {TAG}"})
    assert other.status_code == 422 and other.json()["code"] == "idempotency_key_reused"


def test_an_edit_on_an_old_copy_is_refused(client, admin_token):
    h = auth(admin_token)
    r = client.post("/api/employees", headers=h, json={
        "name": f"Conflict {TAG}", "email": f"conflict.{TAG}@company.com", "password": "Welcome@123",
        "role": "employee", "designation": "Operator"})
    assert r.status_code == 201, r.text
    emp = client.get(f"/api/employees/{r.json()['id']}", headers=h).json()
    v1 = emp["version"]
    assert v1 and len(v1) == 16
    first = client.put(f"/api/employees/{emp['id']}", headers={**h, "If-Match": v1}, json={"designation": "Fitter"})
    assert first.status_code == 200 and first.json()["version"] != v1                    # saved; a new version
    stale = client.put(f"/api/employees/{emp['id']}", headers={**h, "If-Match": v1}, json={"designation": "Welder"})
    assert stale.status_code == 412 and stale.json()["code"] == "edit_conflict"
    assert client.get(f"/api/employees/{emp['id']}", headers=h).json()["designation"] == "Fitter"   # not overwritten
    fresh = client.put(f"/api/employees/{emp['id']}", headers={**h, "If-Match": first.json()["version"]},
                       json={"designation": "Welder"})
    assert fresh.status_code == 200
    assert client.put(f"/api/employees/{emp['id']}", headers=h, json={"is_active": False}).status_code == 200  # no If-Match: as before


@pytest.mark.hr_only
def test_errors_in_the_hr_only_portal(client, admin_token):
    r = client.get("/api/employees/99999999", headers=auth(admin_token))
    assert r.json()["code"] == "not_found" and r.headers.get("x-request-id")
