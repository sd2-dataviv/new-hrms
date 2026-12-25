"""Phase 17 B: SCIM 2.0 provisioning (/api/scim/v2), in-process, the way Microsoft Entra ID and Okta call it.

Covers: the SCIM token (no key / no scim scope / revoked); ServiceProviderConfig, ResourceTypes, Schemas;
list with filter and paging; create (HR told, joined today, an unusable password); PUT keeps what it does
not send; PATCH with Entra's string booleans and Okta's path-less value; deactivation blocks sign-in,
revokes the refresh tokens and tells HR (the employee stays active, no exit case); reactivation; DELETE =
deactivate; manager by our id or externalId; department; employee number; SCIM error format; audit rows.

    pytest tests/test_scim.py -v
"""
import secrets
from datetime import date, datetime, timedelta

import pytest

import app.models.sso  # noqa: F401  (the tables, before the db fixture's create_all)
from app.core.rate_limit import limiter
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.employee import Employee
from app.models.exit import ExitCase
from app.models.integrations import ApiKey
from app.models.notification import Notification
from app.models.refresh_token import RefreshToken
from app.models.sso import ScimLink
from app.routers.integrations import hash_key
from app.services import scim as scim_svc
from app.services import sso as sso_svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

SCIM = "/api/scim/v2"
ENT = "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User"
PATCH = "urn:ietf:params:scim:api:messages:2.0:PatchOp"


def make_key(db, scopes=("scim",), name="Entra provisioning"):
    prefix = "hrms_" + secrets.token_hex(4)
    raw = f"{prefix}_{secrets.token_urlsafe(32)}"
    k = ApiKey(name=name, prefix=prefix, key_hash=hash_key(raw), scopes=list(scopes))
    db.add(k)
    db.commit()
    return k, {"Authorization": f"Bearer {raw}"}


@pytest.fixture
def client(db, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core import errors as app_errors
    from app.core.database import get_db
    from app.routers import scim as router
    monkeypatch.setattr(limiter, "enabled", False)
    api = FastAPI()
    app_errors.install(api)
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


@pytest.fixture
def hr(db):
    return make_employee(db, "Hema", role="admin")


@pytest.fixture
def key(db):
    return make_key(db)


def entra_user(email="Priya.Nair@Acme.test", ext="aad-0001", **kw):
    u = {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:User", ENT], "externalId": ext, "userName": email,
         "active": True, "displayName": "Priya Nair", "title": "Line supervisor",
         "name": {"givenName": "Priya", "familyName": "Nair", "formatted": "Priya Nair"},
         "emails": [{"primary": True, "type": "work", "value": email}],
         "phoneNumbers": [{"type": "work", "value": "+91 98000 12345"}, {"type": "mobile", "value": "+919811111111"}],
         ENT: {"employeeNumber": "E-1001", "department": "Assembly"},
         "addresses": [{"type": "work", "formatted": "Plant 2"}], "preferredLanguage": "en-IN"}
    u.update(kw)
    return u


def scim_error(r, status, scim_type=None):
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/scim+json")
    b = r.json()
    assert b["schemas"] == ["urn:ietf:params:scim:api:messages:2.0:Error"] and b["status"] == str(status)
    assert b["detail"]
    if scim_type:
        assert b.get("scimType") == scim_type, b
    return b


# ─────────────────────────────────────────────────────────────── auth

def test_the_scim_token(db, client):
    scim_error(client.get(f"{SCIM}/Users"), 401)
    scim_error(client.get(f"{SCIM}/Users", headers={"Authorization": "Bearer hrms_nope_nope"}), 401)
    _k, erp = make_key(db, scopes=("employees", "employees_write"), name="ERP")
    b = scim_error(client.get(f"{SCIM}/Users", headers=erp), 403)
    assert "scim" in b["detail"]
    k, ok = make_key(db)
    assert client.get(f"{SCIM}/Users", headers=ok).status_code == 200
    k.revoked_at = datetime.utcnow()
    db.commit()
    scim_error(client.get(f"{SCIM}/Users", headers=ok), 401)
    # the discovery endpoints need the token too
    scim_error(client.get(f"{SCIM}/ServiceProviderConfig"), 401)


def test_discovery_endpoints(db, client, key):
    _k, h = key
    r = client.get(f"{SCIM}/ServiceProviderConfig", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/scim+json")
    assert r.json()["patch"]["supported"] is True and r.json()["bulk"]["supported"] is False
    rt = client.get(f"{SCIM}/ResourceTypes", headers=h).json()
    assert rt["Resources"][0]["endpoint"] == "/Users"
    sc = client.get(f"{SCIM}/Schemas", headers=h).json()
    assert {s["id"] for s in sc["Resources"]} == {"urn:ietf:params:scim:schemas:core:2.0:User", ENT,
                                                  "urn:ietf:params:scim:schemas:core:2.0:Group"}   # §66 phase 6
    assert client.get(f"{SCIM}/Schemas/{ENT}", headers=h).status_code == 200
    scim_error(client.get(f"{SCIM}/Schemas/urn:nope", headers=h), 404)


# ─────────────────────────────────────────────────────────────── create, read, list

def test_create_tells_hr_and_maps_attributes(db, client, hr, key):
    k, h = key
    boss = make_employee(db, "Boss")
    body = entra_user()
    body[ENT]["manager"] = {"value": str(boss.id)}
    r = client.post(f"{SCIM}/Users", headers=h, json=body)
    assert r.status_code == 201, r.text
    u = r.json()
    assert r.headers["location"].endswith(f"/api/scim/v2/Users/{u['id']}")
    emp = db.get(Employee, int(u["id"]))
    assert emp.email == "priya.nair@acme.test" and emp.name == "Priya Nair" and emp.role == "employee"
    assert emp.designation == "Line supervisor" and emp.phone == "+919800012345"        # the work phone
    assert emp.employee_code == "E-1001" and emp.department == "Assembly" and emp.department_id
    assert db.query(Department).filter_by(name="Assembly").count() == 1
    assert emp.reporting_manager_id == boss.id and emp.is_active and emp.join_date.date() == date.today()
    assert emp.hashed_password not in ("", "x") and emp.hashed_password.startswith("$")  # random, unusable
    link = db.query(ScimLink).filter_by(employee_id=emp.id).one()
    assert link.external_id == "aad-0001" and link.api_key_id == k.id and link.blocked_at is None
    assert u["userName"] == "priya.nair@acme.test" and u["active"] is True and u["externalId"] == "aad-0001"
    assert u[ENT]["manager"]["value"] == str(boss.id) and u[ENT]["department"] == "Assembly"
    note = db.query(Notification).filter_by(employee_id=hr.id).one()
    assert "Priya Nair" in note.title and note.link == f"/employees/{emp.id}"
    row = db.query(AuditLog).filter_by(action="scim_user_created").one()
    assert row.performed_by is None and row.details["api_key_id"] == k.id and "Entra" in row.details["api_key"]
    assert row.resource_id == str(emp.id)
    # The same person again: a SCIM uniqueness error, nothing created
    scim_error(client.post(f"{SCIM}/Users", headers=h, json=entra_user(email="PRIYA.NAIR@acme.test")), 409, "uniqueness")
    scim_error(client.post(f"{SCIM}/Users", headers=h, json={"userName": "not-an-email"}), 400, "invalidValue")
    scim_error(client.post(f"{SCIM}/Users", headers=h, content=b"{nope", ), 400, "invalidSyntax")
    taken = entra_user(email="other@acme.test", ext="aad-2")
    taken[ENT]["employeeNumber"] = "e-1001"
    scim_error(client.post(f"{SCIM}/Users", headers=h, json=taken), 409, "uniqueness")
    assert db.query(Employee).filter(Employee.email == "other@acme.test").count() == 0
    refused = db.query(AuditLog).filter_by(action="scim_write_refused").all()
    assert len(refused) == 4 and all(a.status == "failure" for a in refused)


def test_list_filter_and_paging(db, client, key):
    _k, h = key
    for i in range(5):
        make_employee(db, f"Worker{i}")
    client.post(f"{SCIM}/Users", headers=h, json=entra_user())
    r = client.get(f"{SCIM}/Users", headers=h, params={"filter": 'userName eq "PRIYA.nair@acme.test"'})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/scim+json")
    b = r.json()
    assert b["schemas"] == ["urn:ietf:params:scim:api:messages:2.0:ListResponse"]
    assert b["totalResults"] == 1 and b["Resources"][0]["userName"] == "priya.nair@acme.test"
    assert client.get(f"{SCIM}/Users", headers=h, params={"filter": 'userName eq "nobody@acme.test"'}).json() == {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"], "totalResults": 0, "startIndex": 1,
        "itemsPerPage": 0, "Resources": []}
    by_ext = client.get(f"{SCIM}/Users", headers=h, params={"filter": 'externalId eq "aad-0001"'}).json()
    assert by_ext["totalResults"] == 1
    page = client.get(f"{SCIM}/Users", headers=h, params={"startIndex": 2, "count": 2}).json()
    assert page["totalResults"] == 6 and page["startIndex"] == 2 and page["itemsPerPage"] == 2
    ids = [x["id"] for x in client.get(f"{SCIM}/Users", headers=h).json()["Resources"]]
    assert [x["id"] for x in page["Resources"]] == ids[1:3]
    assert client.get(f"{SCIM}/Users", headers=h, params={"count": 0}).json()["Resources"] == []
    scim_error(client.get(f"{SCIM}/Users", headers=h, params={"filter": 'title co "x"'}), 400, "invalidFilter")
    scim_error(client.get(f"{SCIM}/Users", headers=h, params={"filter": 'nickName eq "x"'}), 400, "invalidFilter")
    scim_error(client.get(f"{SCIM}/Users/999999", headers=h), 404)
    scim_error(client.get(f"{SCIM}/Users/not-a-number", headers=h), 404)
    got = client.get(f"{SCIM}/Users/{ids[0]}", headers=h)
    assert got.status_code == 200 and got.json()["id"] == ids[0]


# ─────────────────────────────────────────────────────────────── update

def test_put_changes_what_it_sends(db, client, key):
    _k, h = key
    u = client.post(f"{SCIM}/Users", headers=h, json=entra_user()).json()
    r = client.put(f"{SCIM}/Users/{u['id']}", headers=h, json={
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"], "userName": "priya.nair@acme.test",
        "name": {"givenName": "Priya", "familyName": "Menon"}, "title": "Shift lead", "active": True})
    assert r.status_code == 200, r.text
    emp = db.get(Employee, int(u["id"]))
    assert emp.name == "Priya Menon" and emp.designation == "Shift lead"
    assert emp.department == "Assembly" and emp.employee_code == "E-1001"       # not sent: kept
    assert r.json()["name"]["familyName"] == "Menon"
    row = db.query(AuditLog).filter_by(action="scim_user_updated").one()
    assert row.details["how"] == "put" and row.details["changed"]["designation"] == "Shift lead"
    scim_error(client.put(f"{SCIM}/Users/424242", headers=h, json=entra_user()), 404)


def test_patch_attributes_manager_and_department(db, client, key):
    _k, h = key
    boss = client.post(f"{SCIM}/Users", headers=h, json=entra_user(email="boss@acme.test", ext="aad-boss",
                                                                  displayName="Big Boss",
                                                                  **{ENT: {"employeeNumber": "E-1"}})).json()
    u = client.post(f"{SCIM}/Users", headers=h, json=entra_user()).json()
    ops = [{"op": "Replace", "path": "title", "value": "Quality inspector"},
           {"op": "Add", "path": f"{ENT}:manager", "value": "aad-boss"},                 # by externalId
           {"op": "Replace", "path": f"{ENT}:department", "value": "Quality"},
           {"op": "Replace", "path": 'phoneNumbers[type eq "mobile"].value', "value": "+919822222222"},
           {"op": "Replace", "path": 'phoneNumbers[type eq "work"].value', "value": "+914000000000"},
           {"op": "Replace", "path": "name.familyName", "value": "Pillai"},
           {"op": "Add", "path": "preferredLanguage", "value": "hi-IN"}]                # not kept: ignored
    r = client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": ops})
    assert r.status_code == 200, r.text
    emp = db.get(Employee, int(u["id"]))
    assert emp.designation == "Quality inspector" and emp.reporting_manager_id == int(boss["id"])
    assert emp.department == "Quality" and emp.phone == "+914000000000" and emp.name == "Priya Pillai"
    # Manager by our own id, then removed
    other = make_employee(db, "Manager Two")
    client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "Replace", "path": f"{ENT}:manager", "value": {"value": str(other.id)}}]})
    db.refresh(emp)
    assert emp.reporting_manager_id == other.id
    client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "Remove", "path": f"{ENT}:manager"}]})
    db.refresh(emp)
    assert emp.reporting_manager_id is None
    # An unknown manager is kept as it was, and noted in the audit
    client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "Replace", "path": f"{ENT}:manager", "value": "aad-not-yet"}]})
    db.refresh(emp)
    assert emp.reporting_manager_id is None
    last = db.query(AuditLog).filter_by(action="scim_user_updated").order_by(AuditLog.id.desc()).first()
    assert last.details["changed"]["manager_not_found"] == "aad-not-yet"
    # Okta: no path, an object value
    client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "replace", "value": {"displayName": "P. Pillai", f"{ENT}:employeeNumber": "E-2002"}}]})
    db.refresh(emp)
    assert emp.name == "P. Pillai" and emp.employee_code == "E-2002"
    # Errors: a taken employee number, a bad op, a bad boolean, no Operations
    scim_error(client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "Replace", "path": f"{ENT}:employeeNumber", "value": "e-1"}]}), 409, "uniqueness")
    scim_error(client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "move", "path": "title", "value": "x"}]}), 400, "invalidSyntax")
    scim_error(client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "Replace", "path": "active", "value": "maybe"}]}), 400, "invalidValue")
    scim_error(client.patch(f"{SCIM}/Users/{u['id']}", headers=h, json={"schemas": [PATCH]}), 400, "invalidSyntax")
    db.refresh(emp)
    assert emp.employee_code == "E-2002"


# ─────────────────────────────────────────────────────────────── deactivate / reactivate

def _sessions(db, emp, n=2):
    for i in range(n):
        db.add(RefreshToken(employee_id=emp.id, token_hash=secrets.token_hex(32),
                            expires_at=datetime.utcnow() + timedelta(days=7)))
    db.commit()


def test_deactivate_blocks_sign_in_and_tells_hr(db, client, hr, key):
    _k, h = key
    u = client.post(f"{SCIM}/Users", headers=h, json=entra_user()).json()
    emp = db.get(Employee, int(u["id"]))
    _sessions(db, emp)
    db.query(Notification).delete()
    db.commit()
    # Entra's soft delete: a string boolean, capitalised op
    r = client.patch(f"{SCIM}/Users/{emp.id}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "Replace", "path": "active", "value": "False"}]})
    assert r.status_code == 200 and r.json()["active"] is False
    db.refresh(emp)
    assert sso_svc.sign_in_blocked(db, emp)
    assert emp.is_active is True                                  # NOT made inactive
    assert db.query(ExitCase).filter_by(employee_id=emp.id).count() == 0   # and no exit case
    assert db.query(RefreshToken).filter(RefreshToken.employee_id == emp.id,
                                         RefreshToken.revoked_at.is_(None)).count() == 0
    note = db.query(Notification).filter_by(employee_id=hr.id).one()
    assert "blocked" in note.title.lower() and "no exit" in note.message
    row = db.query(AuditLog).filter_by(action="scim_user_deactivated").one()
    assert row.details["sessions_revoked"] == 2 and row.performed_by is None
    # Again: nothing new
    client.patch(f"{SCIM}/Users/{emp.id}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "replace", "path": "active", "value": False}]})
    assert db.query(Notification).filter_by(employee_id=hr.id).count() == 1
    # Reactivated (Okta style: no path)
    r = client.patch(f"{SCIM}/Users/{emp.id}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "replace", "value": {"active": "True"}}]})
    assert r.status_code == 200 and r.json()["active"] is True
    assert not sso_svc.sign_in_blocked(db, emp)
    assert db.query(Notification).filter_by(employee_id=hr.id).count() == 2
    assert db.query(AuditLog).filter_by(action="scim_user_reactivated").count() == 1


def test_delete_is_deactivate(db, client, hr, key):
    _k, h = key
    u = client.post(f"{SCIM}/Users", headers=h, json=entra_user()).json()
    emp = db.get(Employee, int(u["id"]))
    r = client.delete(f"{SCIM}/Users/{emp.id}", headers=h)
    assert r.status_code == 204
    assert db.get(Employee, emp.id) is not None and sso_svc.sign_in_blocked(db, emp)
    assert client.get(f"{SCIM}/Users/{emp.id}", headers=h).json()["active"] is False
    assert db.query(AuditLog).filter_by(action="scim_user_deactivated").one().details["how"] == "delete"
    scim_error(client.delete(f"{SCIM}/Users/987654", headers=h), 404)
    # Created already inactive (Entra provisioning someone disabled): blocked from the start
    u2 = client.post(f"{SCIM}/Users", headers=h, json=entra_user(email="late@acme.test", ext="aad-9", active=False,
                                                                  **{ENT: {}})).json()
    assert u2["active"] is False and sso_svc.sign_in_blocked(db, db.get(Employee, int(u2["id"])))


def test_existing_employee_is_matched_and_linked(db, client, key):
    """HR's people already exist: Entra finds them by userName and PATCHes them (no duplicate)."""
    _k, h = key
    old = Employee(name="Ravi Kumar", email="Ravi.Kumar@acme.test", hashed_password="x", role="employee")
    db.add(old)
    db.commit()
    found = client.get(f"{SCIM}/Users", headers=h, params={"filter": 'userName eq "ravi.kumar@acme.test"'}).json()
    assert found["totalResults"] == 1 and found["Resources"][0]["id"] == str(old.id)
    assert "externalId" not in found["Resources"][0]
    r = client.patch(f"{SCIM}/Users/{old.id}", headers=h, json={"schemas": [PATCH], "Operations": [
        {"op": "Add", "path": "externalId", "value": "aad-ravi"}]})
    assert r.status_code == 200 and r.json()["externalId"] == "aad-ravi"
    assert db.query(ScimLink).filter_by(employee_id=old.id).one().external_id == "aad-ravi"


def test_the_block_reaches_password_and_sso_checks(db, client, key):
    """auth.login / refresh use sso.sign_in_blocked; the service is what they call."""
    _k, h = key
    u = client.post(f"{SCIM}/Users", headers=h, json=entra_user()).json()
    emp = db.get(Employee, int(u["id"]))
    assert not sso_svc.sign_in_blocked(db, emp)
    client.delete(f"{SCIM}/Users/{emp.id}", headers=h)
    assert sso_svc.sign_in_blocked(db, emp)
    assert isinstance(scim_svc.to_resource(db, emp, "https://x/api/scim/v2"), dict)


def test_scim_never_changes_or_blocks_an_hr_account(client, db, hr, key):
    """Go-live Stage 3 (the user's decision): HR accounts are managed in the HRMS, not by the identity provider."""
    _, h = key
    body = {"schemas": [PATCH], "Operations": [{"op": "Replace", "path": "active", "value": "False"}]}
    b = scim_error(client.patch(f"{SCIM}/Users/{hr.id}", headers=h, json=body), 403)
    assert "managed in the HRMS" in b["detail"]
    scim_error(client.delete(f"{SCIM}/Users/{hr.id}", headers=h), 403)
    db.refresh(hr)
    assert hr.is_active and not sso_svc.sign_in_blocked(db, hr)
    assert db.query(AuditLog).filter(AuditLog.action == "scim_hr_change_refused").count() == 2
