"""Departments and teams as entities.

The risky part of this design is the denormalised `employees.department` name
cached alongside `department_id`. Most of these tests exist to prove the two
cannot drift.
"""

import pytest

from conftest import auth, do_login, unique_name

CAROL = ("carol@company.com", "employee123")


@pytest.fixture(scope="module")
def manager_token(client):
    return do_login(client, CAROL)["access_token"]


def make_department(client, admin_token, prefix, **extra):
    """Create a department whose name is unique to this run.

    Names (and codes) stay unique even after deactivation, so a fixed name like
    "Quality Assurance" makes the SECOND run of the suite fail at setup.
    """
    r = client.post("/api/departments", headers=auth(admin_token), json={
        "name": unique_name(prefix), "description": "Created by the test suite", **extra,
    })
    assert r.status_code == 201, r.text
    return r.json()


def department_id_of(client, admin_token, employee_id):
    """The department row an employee is linked to, found via member rosters
    (the employee API exposes the name, not the id)."""
    for d in client.get("/api/departments", headers=auth(admin_token)).json()["departments"]:
        members = client.get(f"/api/departments/{d['id']}/members", headers=auth(admin_token)).json()["members"]
        if any(m["id"] == employee_id for m in members):
            return d["id"]
    return None


@pytest.fixture(scope="module")
def bob_home_department(client, admin_token, bob_id):
    """Bob's department before these tests move him around; restored at the end."""
    return department_id_of(client, admin_token, bob_id)


@pytest.fixture(scope="module")
def scratch_department(client, admin_token, bob_id, bob_home_department):
    """A department created for these tests, emptied and deactivated afterwards."""
    dept = make_department(client, admin_token, "QA", code=unique_name("QA")[:20])
    yield dept
    if bob_home_department is not None:
        client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                    json={"department_id": bob_home_department})
    client.delete(f"/api/departments/{dept['id']}", headers=auth(admin_token))


class TestBackfill:
    """Every department name an employee carries must be a real Department row,
    and the employee must be linked to it. On a fresh install the migration
    backfill runs before seed.py creates anyone, so seed.py has to do this."""

    def test_existing_strings_became_departments(self, client, admin_token):
        names = {d["name"] for d in client.get(
            "/api/departments", headers=auth(admin_token),
            params={"include_inactive": True}).json()["departments"]}
        employees = client.get("/api/employees", headers=auth(admin_token)).json()
        missing = {e["department"] for e in employees if e.get("department")} - names
        assert not missing, f"department names with no Department row: {missing}"

    def test_employees_are_linked_to_rows(self, client, admin_token):
        """Each employee must appear on the roster of the department they are named in."""
        depts = {d["name"]: d["id"] for d in
                 client.get("/api/departments", headers=auth(admin_token)).json()["departments"]}
        employees = client.get("/api/employees", headers=auth(admin_token)).json()
        unlinked = []
        for e in employees:
            if not e.get("department") or not e.get("is_active", True):
                continue
            dept_id = depts.get(e["department"])
            members = [] if dept_id is None else client.get(
                f"/api/departments/{dept_id}/members", headers=auth(admin_token)).json()["members"]
            if e["id"] not in [m["id"] for m in members]:
                unlinked.append(e["email"])
        assert not unlinked, f"employees not linked to their department: {unlinked}"

    def test_seeded_engineering_department_has_members(self, client, admin_token):
        depts = client.get("/api/departments", headers=auth(admin_token)).json()["departments"]
        eng = next((d for d in depts if d["name"] == "Engineering"), None)
        assert eng is not None, "seeded Engineering department is missing"
        assert eng["headcount"] > 0, "backfill did not link employees to their department"


class TestReadAccess:
    def test_any_authenticated_user_can_list(self, client, alice_token):
        # Knowing which departments exist is not sensitive, and the UI needs it.
        assert client.get("/api/departments", headers=auth(alice_token)).status_code == 200

    def test_tree_is_readable(self, client, alice_token):
        assert client.get("/api/departments/tree", headers=auth(alice_token)).status_code == 200

    def test_member_roster_is_admin_only(self, client, alice_token, manager_token, scratch_department, bob_id):
        for token in (alice_token, manager_token):
            r = client.get(f"/api/departments/{scratch_department['id']}/members", headers=auth(token))
            assert r.status_code == 403


class TestWriteAccess:
    def test_employee_cannot_create(self, client, alice_token):
        r = client.post("/api/departments", headers=auth(alice_token), json={"name": "Shadow IT"})
        assert r.status_code == 403

    def test_manager_cannot_create(self, client, manager_token):
        r = client.post("/api/departments", headers=auth(manager_token), json={"name": "Shadow IT"})
        assert r.status_code == 403

    def test_employee_cannot_reassign_people(self, client, alice_token, scratch_department, bob_id):
        r = client.post(f"/api/departments/assign/{bob_id}", headers=auth(alice_token),
                        json={"department_id": scratch_department["id"]})
        assert r.status_code == 403

    def test_duplicate_names_rejected(self, client, admin_token, scratch_department, bob_id):
        r = client.post("/api/departments", headers=auth(admin_token),
                        json={"name": scratch_department["name"]})
        assert r.status_code == 400


class TestDenormalisedNameStaysTrue:
    """employees.department must always equal departments.name for its id."""

    def test_assignment_updates_the_cached_name(self, client, admin_token, scratch_department, bob_id):
        r = client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                        json={"department_id": scratch_department["id"]})
        assert r.status_code == 200
        assert r.json()["department"] == scratch_department["name"]
        assert r.json()["department_id"] == scratch_department["id"]

    def test_rename_propagates_to_every_member(self, client, admin_token, scratch_department, bob_id):
        """Without propagation the analytics would report a department that no
        longer exists alongside the one that does."""
        client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                    json={"department_id": scratch_department["id"]})

        renamed = unique_name("QE")
        r = client.put(f"/api/departments/{scratch_department['id']}",
                       headers=auth(admin_token), json={"name": renamed})
        assert r.status_code == 200

        # The employee's cached name must have followed the rename.
        emp = client.get(f"/api/employees/{bob_id}", headers=auth(admin_token)).json()
        assert emp["department"] == renamed

        # And the department-grouped analytics must agree.
        dist = client.get("/api/analytics/org/headcount",
                          headers=auth(admin_token)).json()["department_distribution"]
        assert scratch_department["name"] not in dist, "stale department name still in analytics"

        # Restore for the other tests.
        client.put(f"/api/departments/{scratch_department['id']}",
                   headers=auth(admin_token), json={"name": scratch_department["name"]})

    def test_analytics_filter_matches_the_entity(self, client, admin_token, scratch_department, bob_id):
        client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                    json={"department_id": scratch_department["id"]})
        body = client.get("/api/analytics/org/headcount", headers=auth(admin_token),
                          params={"department": scratch_department["name"]}).json()
        assert body["active_employees"] >= 1


class TestHierarchy:
    def test_a_department_cannot_be_its_own_parent(self, client, admin_token, scratch_department, bob_id):
        r = client.put(f"/api/departments/{scratch_department['id']}",
                       headers=auth(admin_token), json={"parent_id": scratch_department["id"]})
        assert r.status_code == 400

    def test_cycles_are_rejected(self, client, admin_token, scratch_department, bob_id):
        """A cycle would make every tree render loop forever."""
        child = client.post("/api/departments", headers=auth(admin_token), json={
            "name": unique_name("QA Automation"), "parent_id": scratch_department["id"],
        })
        assert child.status_code == 201
        child_id = child.json()["id"]

        # Making the parent a child of its own child closes the loop.
        r = client.put(f"/api/departments/{scratch_department['id']}",
                       headers=auth(admin_token), json={"parent_id": child_id})
        assert r.status_code == 400
        assert "cycle" in r.text.lower()

        client.delete(f"/api/departments/{child_id}", headers=auth(admin_token))

    def test_tree_nests_children_under_parents(self, client, admin_token, scratch_department, bob_id):
        child = client.post("/api/departments", headers=auth(admin_token), json={
            "name": unique_name("QA Performance"), "parent_id": scratch_department["id"],
        }).json()

        tree = client.get("/api/departments/tree", headers=auth(admin_token)).json()["tree"]
        parent_node = next((n for n in tree if n["id"] == scratch_department["id"]), None)
        assert parent_node is not None
        assert child["id"] in [c["id"] for c in parent_node["children"]]

        client.delete(f"/api/departments/{child['id']}", headers=auth(admin_token))


class TestTeams:
    def test_team_belongs_to_a_department(self, client, admin_token, scratch_department, bob_id):
        r = client.post("/api/departments/teams", headers=auth(admin_token), json={
            "name": unique_name("Regression Squad"), "department_id": scratch_department["id"],
        })
        assert r.status_code == 201
        assert r.json()["department_id"] == scratch_department["id"]

    def test_assigning_a_team_implies_its_department(self, client, admin_token, scratch_department, bob_id):
        """Letting team and department disagree would make 'which department is
        this employee in' unanswerable."""
        team = client.post("/api/departments/teams", headers=auth(admin_token), json={
            "name": unique_name("Exploratory Squad"), "department_id": scratch_department["id"],
        }).json()

        # Clear any prior department first, then assign by team alone.
        client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                    json={"department_id": scratch_department["id"]})
        r = client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                        json={"team_id": team["id"]})
        assert r.status_code == 200
        assert r.json()["department_id"] == scratch_department["id"]
        assert r.json()["team_id"] == team["id"]

    def test_team_from_another_department_is_rejected(self, client, admin_token, scratch_department, bob_id):
        other = make_department(client, admin_token, "Platform")
        team = client.post("/api/departments/teams", headers=auth(admin_token), json={
            "name": unique_name("Platform Squad"), "department_id": other["id"],
        }).json()

        client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                    json={"department_id": scratch_department["id"]})
        r = client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                        json={"team_id": team["id"]})
        assert r.status_code == 400
        client.delete(f"/api/departments/{other['id']}", headers=auth(admin_token))


class TestDeactivation:
    def test_cannot_deactivate_a_populated_department(self, client, admin_token, scratch_department, bob_id):
        """Deleting out from under employees would orphan them."""
        client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                    json={"department_id": scratch_department["id"]})
        r = client.delete(f"/api/departments/{scratch_department['id']}", headers=auth(admin_token))
        assert r.status_code == 400
        assert "reassign" in r.text.lower()

    def test_deactivates_once_empty(self, client, admin_token, scratch_department, bob_id,
                                    bob_home_department):
        # Put Bob back where he started, leaving the scratch department empty.
        home = bob_home_department or make_department(client, admin_token, "Home")["id"]
        client.post(f"/api/departments/assign/{bob_id}", headers=auth(admin_token),
                    json={"department_id": home})
        r = client.delete(f"/api/departments/{scratch_department['id']}", headers=auth(admin_token))
        assert r.status_code == 204
