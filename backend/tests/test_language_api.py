"""Phase 7 C over HTTP: an employee chooses the language of their own screens.

    HR_API_URL=http://localhost:8031 pytest tests/test_language_api.py
"""
from conftest import auth


def test_an_employee_sets_their_language(client, alice_token, alice_id, bob_id):
    t = auth(alice_token)
    try:
        r = client.put(f"/api/employees/{alice_id}", headers=t, json={"language": "hi"})
        assert r.status_code == 200 and r.json()["language"] == "hi", r.text
        assert client.get("/api/auth/me", headers=t).json()["language"] == "hi"
        assert client.put(f"/api/employees/{alice_id}", headers=t, json={"language": "fr"}).status_code == 422
        # Not someone else's, and the self-service limit still holds (no role change)
        assert client.put(f"/api/employees/{bob_id}", headers=t, json={"language": "ar"}).status_code == 403
        r = client.put(f"/api/employees/{alice_id}", headers=t, json={"language": "ar", "role": "admin"})
        assert r.status_code == 403
        me = client.get("/api/auth/me", headers=t).json()
        assert me["role"] == "employee" and me["language"] == "hi"
    finally:
        client.put(f"/api/employees/{alice_id}", headers=t, json={"language": "en"})
