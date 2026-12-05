"""Role-based access, checked route by route against the running stack.

    HR_API_URL=http://localhost:8031 pytest tests/test_rbac_matrix_api.py

1. Every API route that needs the HR Head (require_admin) or a permission
   (require_permission) is called as an employee (Alice) and as a manager
   (Carol): each must answer 401/403 unless that role holds the permission.
   The list comes from the app itself, so a new route is covered automatically.
2. Employees can't read each other's records; a manager reads only their team.
"""
import re

import pytest
from fastapi.routing import APIRoute

from app.core.permissions import ROLE_PERMISSIONS
from conftest import auth

try:                     # the app's routes, to know what each one needs
    import app.main as app_main
except Exception:        # pragma: no cover  (no backend code next to the tests)
    app_main = None


def _needs(route: APIRoute) -> tuple[bool, set[str]]:
    admin, perms = False, set()

    def walk(dep):
        nonlocal admin
        for sub in dep.dependencies:
            name = getattr(sub.call, "__qualname__", "")
            if "require_admin" in name:
                admin = True
            if "require_permission" in name and sub.call.__closure__:
                perms.update(c.cell_contents for c in sub.call.__closure__ if isinstance(c.cell_contents, str))
            walk(sub)
    walk(route.dependant)
    return admin, perms


def _guarded_routes():
    if app_main is None:
        return []
    out = []
    for inc in app_main.app.routes:
        if type(inc).__name__ != "_IncludedRouter":
            continue
        for r in inc.original_router.routes:
            if isinstance(r, APIRoute):
                admin, perms = _needs(r)
                if admin or perms:
                    for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
                        out.append((m, "/api" + r.path, admin, frozenset(perms)))
    return sorted(set(out))


ROUTES = _guarded_routes()


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "999999", path)


@pytest.mark.skipif(not ROUTES, reason="the backend code is needed to list its routes")
@pytest.mark.parametrize("role", ["employee", "manager"])
def test_guarded_routes_refuse_roles_without_the_permission(client, alice_token, request, role):
    token = alice_token if role == "employee" else request.getfixturevalue("manager_token")
    held = ROLE_PERMISSIONS[role]
    leaks = []
    for method, path, admin, perms in ROUTES:
        if not admin and perms <= held:
            continue                                       # this role may call it
        r = client.request(method, _concrete(path), headers=auth(token), json={})
        if r.status_code not in (401, 403):
            leaks.append(f"{method} {path} -> {r.status_code}")
    assert not leaks, f"{role} reached HR-only routes:\n" + "\n".join(leaks)
    assert len(ROUTES) > 80                               # the list really came from the app


@pytest.fixture(scope="module")
def manager_token(client):
    from conftest import do_login
    return do_login(client, ("carol@company.com", "employee123"))["access_token"]


@pytest.mark.parametrize("path", [
    "/api/employees/{bob}",
    "/api/payroll/{bob}",
    "/api/leaves/balance/{bob}",
    "/api/leaves/history/{bob}",
    "/api/leaves/extras/{bob}",
    "/api/attendance/monthly-report/{bob}?month=11&year=2026",
    "/api/shifts/employee/{bob}",
])
def test_an_employee_cannot_read_a_colleague(client, alice_token, bob_id, path):
    r = client.get(path.format(bob=bob_id), headers=auth(alice_token))
    assert r.status_code in (403, 404), f"{path}: {r.status_code}"


def test_a_manager_reads_the_team_but_not_payroll_or_outsiders(client, manager_token, bob_id, admin_id):
    assert client.get(f"/api/attendance/monthly-report/{bob_id}?month=11&year=2026",
                      headers=auth(manager_token)).status_code == 200            # Bob reports to Carol
    assert client.get(f"/api/payroll/{bob_id}", headers=auth(manager_token)).status_code == 403
    assert client.get(f"/api/attendance/monthly-report/{admin_id}?month=11&year=2026",
                      headers=auth(manager_token)).status_code == 403          # not in her team


def test_employee_actions_stay_their_own(client, alice_token, bob_id):
    # A correction or a comp-off claim is always for yourself: no employee_id to point elsewhere
    r = client.get("/api/leaves/comp-off?scope=team", headers=auth(alice_token))
    assert r.status_code == 403
    r = client.get("/api/attendance/corrections?scope=team", headers=auth(alice_token))
    assert r.status_code in (200, 403) and (r.status_code == 403 or r.json() == [] or all(
        c["employee_id"] != bob_id for c in (r.json() if isinstance(r.json(), list) else r.json().get("items", []))))
