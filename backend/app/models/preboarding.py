"""
Phase 11 C: pre-boarding (from the accepted offer to "ready to join").

  Preboarding     one per candidate: what they filled in, section by section
                  (personal, bank, ids, nominees, documents, faces, consent), each with
                  its state (empty / filled / submitted / verified / returned + HR's note),
                  and the background check (BGV)
  CandidateFile   a document or a face photo they uploaded (and, for a face, what the
                  face model said about it)
  JoinerDocument  Phase 5 (ONB-02): one document a joiner owes, with its due date (from the
                  onboarding template's set, or the country list); before Day 1 its file is a
                  CandidateFile, after it a vault document
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from app.core.fieldcrypt import SealedJSON, SealedString   # 28 O: encrypted in the database
from sqlalchemy.orm import relationship

from app.core.database import Base

SECTIONS = ("personal", "bank", "ids", "nominees", "documents", "faces", "consent")
SECTION_STATES = ("empty", "filled", "submitted", "verified", "returned")
BGV_STATES = ("not_started", "in_progress", "clear", "discrepancy")
DOC_KINDS = ("photo", "pan_card", "aadhaar_masked", "passport", "visa", "national_id", "education", "relieving",
             "bank_proof", "other")
FACE_SLOTS = (1, 2, 3)


class Preboarding(Base):
    __tablename__ = "preboardings"

    id            = Column(Integer, primary_key=True, index=True)
    candidate_id  = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, unique=True)
    data          = Column(SealedJSON, nullable=False, default=dict)  # {section: {...}}; 28 O: encrypted
    sections      = Column(JSON, nullable=False, default=dict)       # {section: {status, note, at, by}}
    submitted_at  = Column(DateTime, nullable=True)
    consent_at    = Column(DateTime, nullable=True)
    bgv_status    = Column(String(20), nullable=False, default="not_started")
    bgv_note      = Column(String(500), nullable=True)
    bgv_file      = Column(String(200), nullable=True)
    bgv_override  = Column(String(300), nullable=True)               # HR's reason to go ahead without "clear"
    # 48 B2: {by, by_name, at, risk_owner_id, risk_owner, note, file, file_name}
    bgv_override_info = Column(JSON, nullable=True)
    bgv_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    bgv_at        = Column(DateTime, nullable=True)
    ready_at      = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at    = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    candidate = relationship("Candidate")


class CandidateFile(Base):
    __tablename__ = "candidate_files"

    id           = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    kind         = Column(String(20), nullable=False)                 # a DOC_KIND, or "face"
    slot         = Column(Integer, nullable=True)                     # faces: 1, 2, 3
    name         = Column(String(120), nullable=False)
    stored       = Column(String(200), nullable=False)
    content_type = Column(String(40), nullable=False)
    size         = Column(Integer, nullable=False)
    sha256       = Column(String(64), nullable=False)
    check        = Column(JSON, nullable=True)                        # faces: {ok, reason, score, liveness, box}
    restricted   = Column(Boolean, nullable=False, default=False)     # Phase 5: only HR who see restricted documents
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)


JOINER_DOC_STATES = ("missing", "uploaded", "verified", "returned", "waived")


class JoinerDocument(Base):
    __tablename__ = "joiner_documents"
    __table_args__ = (UniqueConstraint("candidate_id", "key", name="uq_joiner_document_key"),)

    id                = Column(Integer, primary_key=True, index=True)
    candidate_id      = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    key               = Column(String(20), nullable=False)               # a DOC_KIND or the set's own key
    label             = Column(String(120), nullable=False)
    required          = Column(Boolean, nullable=False, default=True)
    due_date          = Column(Date, nullable=False)
    restricted        = Column(Boolean, nullable=False, default=False)
    status            = Column(String(10), nullable=False, default="missing")
    vault_kind        = Column(String(20), nullable=True)                # the vault kind once sent after Day 1
    candidate_file_id = Column(Integer, ForeignKey("candidate_files.id", ondelete="SET NULL"), nullable=True)
    vault_document_id = Column(Integer, ForeignKey("employee_id_documents.id", ondelete="SET NULL"), nullable=True)
    sign_request_id   = Column(Integer, ForeignKey("sign_requests.id", ondelete="SET NULL"), nullable=True)
    note              = Column(String(300), nullable=True)               # HR's reason when it is sent back
    waive_reason      = Column(String(300), nullable=True)
    waived_by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    waived_at         = Column(DateTime, nullable=True)
    reminded_at       = Column(DateTime, nullable=True)
    created_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at        = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    candidate = relationship("Candidate")
