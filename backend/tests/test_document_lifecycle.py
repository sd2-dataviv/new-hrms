"""Document lifecycle and access control.

Regression guard for a real vulnerability: /documents/download/{filename} and
/documents/html/{filename} performed NO ownership check, so any authenticated
employee could fetch any document — payslips included — by filename, and
filenames are predictable (`{type}_{employee_id}_{timestamp}.pdf`).
"""

import pytest

from conftest import auth


@pytest.fixture(scope="module")
def bobs_document(client, admin_token, bob_id):
    """A document belonging to Bob, generated and published by an admin."""
    r = client.post("/api/documents/generate", headers=auth(admin_token), json={
        "employee_id": bob_id, "document_type": "offer_letter",
        "position": "Principal Engineer", "start_date": "2026-09-01",
    })
    assert r.status_code == 200
    docs = client.get(f"/api/documents/list/{bob_id}", headers=auth(admin_token)).json()
    doc = next(d for d in docs if d["document_type"] == "offer_letter")
    client.post(f"/api/documents/{doc['id']}/publish", headers=auth(admin_token))
    return client.get(f"/api/documents/list/{bob_id}", headers=auth(admin_token)).json()[0]


class TestCrossEmployeeDocumentAccess:
    def test_cannot_download_another_employees_document(self, client, alice_token, bobs_document):
        r = client.get(f"/api/documents/download/{bobs_document['filename']}", headers=auth(alice_token))
        # 404 not 403 — confirming existence would itself leak that a colleague
        # has this document.
        assert r.status_code == 404, "another employee's document was downloadable"
        assert r.content[:4] != b"%PDF"

    def test_cannot_read_another_employees_document_html(self, client, alice_token, bobs_document):
        r = client.get(f"/api/documents/html/{bobs_document['filename']}", headers=auth(alice_token))
        assert r.status_code == 404
        assert "Bob" not in r.text

    def test_owner_can_download_published_document(self, client, bob_token, bobs_document):
        r = client.get(f"/api/documents/download/{bobs_document['filename']}", headers=auth(bob_token))
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"

    def test_admin_can_download_anything(self, client, admin_token, bobs_document):
        r = client.get(f"/api/documents/download/{bobs_document['filename']}", headers=auth(admin_token))
        assert r.status_code == 200


class TestLifecycleStates:
    @pytest.fixture
    def draft_doc(self, client, admin_token, alice_id):
        client.post("/api/documents/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "document_type": "experience_letter",
        })
        docs = client.get("/api/documents", headers=auth(admin_token),
                          params={"employee_id": alice_id, "document_type": "experience_letter"}).json()
        return max(docs["documents"], key=lambda d: d["version"])

    def test_generated_documents_start_as_draft(self, draft_doc):
        assert draft_doc["status"] == "draft"

    def test_employee_cannot_see_a_draft(self, client, alice_token, alice_id, draft_doc):
        listed = client.get(f"/api/documents/list/{alice_id}", headers=auth(alice_token)).json()
        assert draft_doc["filename"] not in [d["filename"] for d in listed]

    def test_employee_cannot_download_a_draft(self, client, alice_token, draft_doc):
        r = client.get(f"/api/documents/download/{draft_doc['filename']}", headers=auth(alice_token))
        assert r.status_code == 403
        assert "draft" in r.text.lower()

    def test_publishing_makes_it_downloadable(self, client, admin_token, alice_token, draft_doc):
        assert client.post(f"/api/documents/{draft_doc['id']}/publish",
                           headers=auth(admin_token)).status_code == 200
        r = client.get(f"/api/documents/download/{draft_doc['filename']}", headers=auth(alice_token))
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"

    def test_revoking_withdraws_access(self, client, admin_token, alice_token, draft_doc):
        client.post(f"/api/documents/{draft_doc['id']}/publish", headers=auth(admin_token))
        client.post(f"/api/documents/{draft_doc['id']}/revoke",
                    headers=auth(admin_token), json={"reason": "issued in error"})
        r = client.get(f"/api/documents/download/{draft_doc['filename']}", headers=auth(alice_token))
        assert r.status_code == 403
        assert "revoked" in r.text.lower()

    def test_revoked_cannot_be_republished(self, client, admin_token, draft_doc):
        client.post(f"/api/documents/{draft_doc['id']}/revoke", headers=auth(admin_token), json={"reason": "issued in error"})
        r = client.post(f"/api/documents/{draft_doc['id']}/publish", headers=auth(admin_token))
        assert r.status_code == 400


class TestVersioning:
    def test_regenerating_supersedes_and_archives(self, client, admin_token, alice_id):
        for _ in range(2):
            client.post("/api/documents/generate", headers=auth(admin_token), json={
                "employee_id": alice_id, "document_type": "relieving_letter",
                "last_working_day": "2026-09-01",
            })
        docs = client.get("/api/documents", headers=auth(admin_token), params={
            "employee_id": alice_id, "document_type": "relieving_letter"}).json()["documents"]
        assert len(docs) >= 2
        newest = max(docs, key=lambda d: d["version"])
        older = [d for d in docs if d["version"] < newest["version"]]
        assert newest["version"] >= 2
        assert newest["supersedes"] is not None
        # The previous version survives — an issued letter must remain reproducible.
        assert all(d["status"] == "archived" for d in older)


class TestEmployeePrivileges:
    """The rule the customer asked for: admins generate, employees only download."""

    @pytest.mark.parametrize("doc_type", ["payslip", "offer_letter", "appraisal_letter"])
    def test_employee_cannot_generate_anything(self, client, alice_token, alice_id, doc_type):
        r = client.post("/api/documents/generate", headers=auth(alice_token), json={
            "employee_id": alice_id, "document_type": doc_type, "month": 7, "year": 2026,
        })
        assert r.status_code == 403

    def test_employee_cannot_reach_the_admin_register(self, client, alice_token):
        assert client.get("/api/documents", headers=auth(alice_token)).status_code == 403

    @pytest.mark.parametrize("action", ["publish", "revoke", "archive"])
    def test_employee_cannot_drive_lifecycle(self, client, alice_token, bobs_document, action):
        r = client.post(f"/api/documents/{bobs_document['id']}/{action}",
                        headers=auth(alice_token), json={})
        assert r.status_code == 403

    def test_employee_cannot_compute_payroll(self, client, alice_token, alice_id):
        r = client.post(f"/api/payroll/compute/{alice_id}/7/2026", headers=auth(alice_token), json={})
        assert r.status_code == 403

    def test_employee_listing_hides_admin_metadata(self, client, alice_token, alice_id):
        docs = client.get(f"/api/documents/list/{alice_id}", headers=auth(alice_token)).json()
        for d in docs:
            # Who issued it and who has read it is not the employee's business.
            assert "download_count" not in d
            assert "created_by" not in d
            assert "revoke_reason" not in d


class TestDownloadAuditing:
    def test_download_is_recorded(self, client, admin_token, bob_token, bobs_document):
        before = client.get("/api/audit/logs", headers=auth(admin_token),
                            params={"action": "document_downloaded"}).json()["total"]
        client.get(f"/api/documents/download/{bobs_document['filename']}", headers=auth(bob_token))
        after = client.get("/api/audit/logs", headers=auth(admin_token),
                           params={"action": "document_downloaded"}).json()["total"]
        assert after > before, "document downloads are not being audited"

    def test_denied_cross_access_is_recorded(self, client, admin_token, alice_token, bobs_document):
        client.get(f"/api/documents/download/{bobs_document['filename']}", headers=auth(alice_token))
        events = client.get("/api/audit/security-events", headers=auth(admin_token)).json()["events"]
        reasons = [(e.get("details") or {}).get("reason") for e in events]
        assert "document_ownership_violation" in reasons
