"""Document integrity and signing.

SCOPE — read before relying on this:

This provides TAMPER-EVIDENCE, not a PKI digital signature. It proves a PDF has
not been altered since this server signed it, and records who signed and when.
It does NOT produce a signature an outside party (a bank, a court, another
company) can verify independently, because verification requires SECRET_KEY.

For externally verifiable signatures you need an X.509 certificate and a
PDF-signing library such as pyHanko — a separate piece of work with a
certificate-procurement step, not a drop-in change here.
"""

import hashlib
import hmac
import os
from datetime import datetime

from fastapi import HTTPException

from app.core.config import settings


def content_hash(pdf_bytes: bytes) -> str:
    """SHA-256 of the document as written to disk."""
    return hashlib.sha256(pdf_bytes).hexdigest()


def hash_file(path: str) -> str | None:
    """Re-hash a stored document. None if the file is missing."""
    if not os.path.exists(path):
        return None
    from app.services import filestore                          # 28 O: the plain file's hash
    return filestore.sha256_of(path)


def sign(doc_hash: str, signer_id: int, signed_at: datetime) -> str:
    """HMAC binding the content to the signer and the moment of signing.

    Signing the hash alone would let a signature be lifted from one document
    and attached to another with the same content; including the signer and
    timestamp ties it to this specific act.
    """
    payload = f"{doc_hash}:{signer_id}:{signed_at.isoformat()}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), payload, hashlib.sha256).hexdigest()


def verify(doc) -> dict:
    """Check a stored document against its recorded hash and signature.

    Returns a report rather than a bare bool — "the file is missing" and "the
    file was edited" are different problems and the caller should be able to
    tell them apart.
    """
    if not doc.content_hash:
        return {"verified": False, "reason": "no_hash_recorded",
                "detail": "Generated before integrity hashing existed."}

    try:
        actual = hash_file(doc.file_path)
    except HTTPException as e:
        if e.status_code != 409:
            raise
        actual = ""                                             # sealed, and changed on disk
    if actual is None:
        return {"verified": False, "reason": "file_missing",
                "detail": "The stored file is no longer on disk."}

    if actual != doc.content_hash:
        return {"verified": False, "reason": "content_modified",
                "detail": "The file on disk does not match the hash recorded at generation."}

    if doc.signature:
        expected = sign(doc.content_hash, doc.signed_by, doc.signed_at)
        if not hmac.compare_digest(expected, doc.signature):
            return {"verified": False, "reason": "signature_invalid",
                    "detail": "The signature does not match this document's signer or timestamp."}
        return {"verified": True, "signed": True,
                "detail": "Content unchanged and signature valid."}

    return {"verified": True, "signed": False,
            "detail": "Content unchanged since generation. Not signed."}
