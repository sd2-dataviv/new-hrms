"""
Roadmap 28 O: the company's digital seal on signed letters (PAdES, pyHanko).

  seal_for(db, entity)           the company's seal: made at first (a self-made certificate: changes to the PDF are
                                 detected, but Adobe shows the signer as not trusted), or uploaded (.pfx: a document-
                                 signing certificate, e.g. a Class 3 organisation DSC)
  upload(db, hr, entity, pfx, password)
  seal_pdf(db, entity, pdf, reason)   the PDF with the seal
  check(db, pdf)                 {ours (a hash we signed), sealed, intact, signer, signed_at, what}
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.company_seal import CompanySeal
from app.services import secretbox


def _make(entity_name: str):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{entity_name[:50]} document seal"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, entity_name[:60])])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    return (cert.public_bytes(serialization.Encoding.PEM).decode(),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode(), cert)


def seal_for(db: Session, entity) -> CompanySeal:
    eid = entity.id if entity is not None else None
    s = db.query(CompanySeal).filter(CompanySeal.entity_id == eid, CompanySeal.is_active == True).first()  # noqa: E712
    if s is None:
        cert_pem, key_pem, cert = _make(getattr(entity, "legal_name", None) or getattr(entity, "name", None) or "HRMS")
        s = CompanySeal(entity_id=eid, source="generated", cert_pem=cert_pem, key_sealed=secretbox.seal(key_pem),
                        subject=cert.subject.rfc4514_string()[:200], valid_to=cert.not_valid_after_utc.replace(tzinfo=None),
                        is_active=True)
        db.add(s)
        db.commit()
    return s


def upload(db: Session, hr, entity, pfx: bytes, password: str | None) -> CompanySeal:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.serialization import pkcs12
    try:
        key, cert, extra = pkcs12.load_key_and_certificates(pfx, (password or "").encode() or None)
    except ValueError:
        raise HTTPException(422, [{"loc": ["body", "password"], "msg": "The .pfx file or its password is not right",
                                   "type": "value_error"}]) from None
    if key is None or cert is None:
        raise HTTPException(422, [{"loc": ["body", "file"], "msg": "The .pfx has no key and certificate",
                                   "type": "value_error"}])
    if cert.not_valid_after_utc < dt.datetime.now(dt.timezone.utc):
        raise HTTPException(422, [{"loc": ["body", "file"], "msg": "This certificate has expired", "type": "value_error"}])
    eid = entity.id if entity is not None else None
    for old in db.query(CompanySeal).filter(CompanySeal.entity_id == eid, CompanySeal.is_active == True):  # noqa: E712
        old.is_active = False
    chain = "".join(c.public_bytes(serialization.Encoding.PEM).decode() for c in extra or [])
    s = CompanySeal(entity_id=eid, source="uploaded", cert_pem=cert.public_bytes(serialization.Encoding.PEM).decode(),
                    chain_pem=chain or None,
                    key_sealed=secretbox.seal(key.private_bytes(serialization.Encoding.PEM,
                                                                serialization.PrivateFormat.PKCS8,
                                                                serialization.NoEncryption()).decode()),
                    subject=cert.subject.rfc4514_string()[:200], valid_to=cert.not_valid_after_utc.replace(tzinfo=None),
                    uploaded_by=getattr(hr, "id", None), is_active=True)
    db.add(s)
    db.commit()
    return s


def _signer(s: CompanySeal):
    from asn1crypto import keys as akeys
    from asn1crypto import pem
    from asn1crypto import x509 as ax509
    from pyhanko.sign import signers
    from pyhanko_certvalidator.registry import SimpleCertificateStore

    def der(text: str) -> list[bytes]:
        return [d for _t, _h, d in pem.unarmor(text.encode(), multiple=True)]
    cert = ax509.Certificate.load(der(s.cert_pem)[0])
    chain = [ax509.Certificate.load(d) for d in der(s.chain_pem)] if s.chain_pem else []
    key = akeys.PrivateKeyInfo.load(der(secretbox.open_(s.key_sealed))[0])
    return signers.SimpleSigner(signing_cert=cert, signing_key=key,
                                cert_registry=SimpleCertificateStore.from_certs([cert, *chain])), cert


def seal_pdf(db: Session, entity, pdf: bytes, reason: str) -> bytes:
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers
    signer, _ = _signer(seal_for(db, entity))
    w = IncrementalPdfFileWriter(io.BytesIO(pdf))
    meta = signers.PdfSignatureMetadata(field_name=f"CompanySeal{dt.datetime.utcnow():%H%M%S%f}", reason=reason[:120],
                                        location="HRMS")
    return signers.sign_pdf(w, meta, signer=signer).getvalue()


def check(db: Session, pdf: bytes) -> dict:
    """Is this a PDF we signed (its hash on record), and is every seal in it intact?"""
    from app.models.candidate import Offer
    sha = hashlib.sha256(pdf).hexdigest()
    o = db.query(Offer).filter(Offer.pdf_sha256 == sha).first()
    out = {"sha256": sha, "ours": o is not None, "what": None, "sealed": False, "intact": None, "seals": []}
    if o is not None:
        out["what"] = f"{'Appointment letter' if (o.kind or 'offer') == 'appointment' else 'Offer'} for " \
                      f"{o.candidate.name if o.candidate else '?'}, version {o.version}"
    else:
        from app.models.esign import SignRequest                      # 28 R: an agreement signed by everyone
        sr = db.query(SignRequest).filter(SignRequest.final_sha256 == sha).first()
        if sr is not None:
            names = ", ".join(s.name for s in sr.signers if s.status == "signed")
            out.update(ours=True, what=f"{sr.title} ({sr.number}), signed by {names}", request_id=sr.id)
    try:
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.validation import validate_pdf_signature
        from pyhanko_certvalidator import ValidationContext
        r = PdfFileReader(io.BytesIO(pdf))
        roots = []
        from asn1crypto import pem
        from asn1crypto import x509 as ax509
        for s in db.query(CompanySeal):
            roots += [ax509.Certificate.load(d) for _t, _h, d in pem.unarmor(s.cert_pem.encode(), multiple=True)]
        for e in r.embedded_signatures:
            st = validate_pdf_signature(e, ValidationContext(trust_roots=roots or None))
            out["seals"].append({"field": e.field_name, "intact": bool(st.intact), "ours": bool(st.trusted),
                                 "signer": st.signing_cert.subject.human_friendly if st.signing_cert else None,
                                 "signed_at": st.signer_reported_dt.isoformat() if st.signer_reported_dt else None,
                                 "covers_whole_file": st.coverage.name == "ENTIRE_FILE" if st.coverage else None})
        out["sealed"] = bool(out["seals"])
        out["intact"] = all(s["intact"] for s in out["seals"]) if out["seals"] else None
    except Exception as e:  # noqa: BLE001  (not a PDF, or broken)
        out["error"] = f"Not a readable PDF: {str(e)[:120]}"
    return out
