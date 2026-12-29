"""New document types, expiry, and integrity verification."""

import os
import subprocess

import pytest

from conftest import auth

# Every type the system claims to support must actually render.
# The backend container the stored PDFs live in (e.g. hrms-runs-backend-1, scripts/e2e_stack.sh).
BACKEND_CONTAINER = os.environ.get("HR_BACKEND_CONTAINER", "hr-backend")

ALL_TYPES = [
    "offer_letter",
    "appointment_letter",
    "employment_verification_letter",
    "experience_letter",
    "relieving_letter",
    "promotion_letter",
    "appraisal_letter",
    "warning_letter",
]


class TestAllTemplatesRender:
    @pytest.mark.parametrize("doc_type", ALL_TYPES)
    def test_admin_can_generate_every_type(self, client, admin_token, alice_id, doc_type):
        r = client.post("/api/documents/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "document_type": doc_type,
            "position": "Senior Engineer", "start_date": "2026-08-01",
            "new_position": "Lead Engineer", "effective_date": "2026-09-01",
            "revised_salary": "95000", "last_working_day": "2026-09-30",
            "message": "Issued for verification purposes.",
            "subject": "Conduct", "remarks": "Please note.", "note": "Reference note.",
        })
        assert r.status_code == 200, f"{doc_type} failed to render: {r.text[:200]}"
        assert r.content[:4] == b"%PDF"
        assert len(r.content) > 1000, f"{doc_type} produced a suspiciously small PDF"

    def test_unknown_type_is_rejected(self, client, admin_token, alice_id):
        r = client.post("/api/documents/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "document_type": "forged_letter",
        })
        assert r.status_code == 400


class TestExpiry:
    @pytest.fixture
    def verification_doc(self, client, admin_token, alice_id):
        client.post("/api/documents/generate", headers=auth(admin_token), json={
            "employee_id": alice_id,
            "document_type": "employment_verification_letter",
        })
        docs = client.get("/api/documents", headers=auth(admin_token), params={
            "employee_id": alice_id,
            "document_type": "employment_verification_letter",
        }).json()["documents"]
        return max(docs, key=lambda d: d["version"])

    def test_verification_letter_gets_an_expiry(self, verification_doc):
        # A bank should not accept one of these a year later.
        assert verification_doc["expires_at"] is not None
        assert verification_doc["is_expired"] is False

    def test_offer_letter_does_not_expire(self, client, admin_token, alice_id):
        client.post("/api/documents/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "document_type": "offer_letter",
            "position": "Engineer", "start_date": "2026-08-01",
        })
        docs = client.get("/api/documents", headers=auth(admin_token), params={
            "employee_id": alice_id, "document_type": "offer_letter"}).json()["documents"]
        assert max(docs, key=lambda d: d["version"])["expires_at"] is None


class TestIntegrityVerification:
    @pytest.fixture
    def signed_doc(self, client, admin_token, bob_id):
        client.post("/api/documents/generate", headers=auth(admin_token), json={
            "employee_id": bob_id, "document_type": "appointment_letter",
            "position": "Staff Engineer", "start_date": "2026-08-15",
        })
        docs = client.get("/api/documents", headers=auth(admin_token), params={
            "employee_id": bob_id, "document_type": "appointment_letter"}).json()["documents"]
        doc = max(docs, key=lambda d: d["version"])
        client.post(f"/api/documents/{doc['id']}/sign", headers=auth(admin_token))
        return doc

    def test_generation_records_a_content_hash(self, signed_doc):
        assert signed_doc["content_hash"], "no integrity hash recorded at generation"
        assert len(signed_doc["content_hash"]) == 64

    def test_signed_document_verifies(self, client, admin_token, signed_doc):
        r = client.get(f"/api/documents/{signed_doc['id']}/verify", headers=auth(admin_token))
        body = r.json()
        assert body["verified"] is True
        assert body["signed"] is True
        assert body["signed_by"]

    def test_tampering_with_the_file_is_detected(self, client, admin_token, signed_doc):
        """The case a database record alone cannot catch: someone edits the PDF
        on disk after it was issued."""
        subprocess.run(
            ["docker", "exec", BACKEND_CONTAINER, "sh", "-c",
             f"echo tampered >> /app/stored_documents/{signed_doc['filename']}"],
            check=True, capture_output=True,
        )
        body = client.get(f"/api/documents/{signed_doc['id']}/verify", headers=auth(admin_token)).json()
        assert body["verified"] is False
        assert body["reason"] == "content_modified"

    def test_revoked_document_cannot_be_signed(self, client, admin_token, signed_doc):
        client.post(f"/api/documents/{signed_doc['id']}/revoke", headers=auth(admin_token), json={"reason": "issued in error"})
        r = client.post(f"/api/documents/{signed_doc['id']}/sign", headers=auth(admin_token))
        assert r.status_code == 400

    def test_employee_cannot_sign_or_verify(self, client, alice_token, signed_doc):
        assert client.post(f"/api/documents/{signed_doc['id']}/sign",
                           headers=auth(alice_token)).status_code == 403
        assert client.get(f"/api/documents/{signed_doc['id']}/verify",
                          headers=auth(alice_token)).status_code == 403
