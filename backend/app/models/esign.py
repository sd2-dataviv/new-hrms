"""
Roadmap 28 R: e-sign for any document (NDA, contract, service agreement).

  SignTemplate   a reusable document: HTML with {{fields}} and {{signature:N}} spots; versioned
  SignRequest    one document to get signed: from a template (HTML kept as sent) or an uploaded PDF;
                 draft -> sent -> partly_signed -> completed / declined / expired / cancelled
  SignSigner     who signs (an employee, a joiner, a payee or anyone outside), in order; or a copy-to
  SignLink       the link an outside signer opens, with its one-time code and session
  SignEvent      the audit trail: sent, opened, code, signed, declined, reminded, ...
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

KINDS = ("nda", "contract", "service_agreement", "consultant_agreement", "addendum", "other")
KIND_LABELS = {"nda": "NDA", "contract": "Employment contract", "service_agreement": "Service agreement",
               "consultant_agreement": "Consultant agreement", "addendum": "Addendum / amendment", "other": "Other"}
STATUSES = ("draft", "sent", "partly_signed", "completed", "declined", "expired", "cancelled")
OPEN = ("sent", "partly_signed")
ROLES = ("signer", "company", "copy")
PARTIES = ("employee", "candidate", "payee", "outside")


class SignTemplate(Base):
    __tablename__ = "sign_templates"

    id         = Column(Integer, primary_key=True, index=True)
    name       = Column(String(150), nullable=False)
    kind       = Column(String(30), nullable=False, default="other")
    entity_id  = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    html       = Column(Text, nullable=False)
    version    = Column(Integer, nullable=False, default=1)
    starter    = Column(String(40), nullable=True)                 # copied from a starter template
    signer_fields = Column(JSON, nullable=True)                    # Phase 5: [{key, label, kind, required}] the signer fills
    is_active  = Column(Boolean, nullable=False, default=True)
    created_by = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class SignRequest(Base):
    __tablename__ = "sign_requests"

    id              = Column(Integer, primary_key=True, index=True)
    title           = Column(String(200), nullable=False)
    kind            = Column(String(30), nullable=False, default="other", index=True)
    entity_id       = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    source          = Column(String(10), nullable=False, default="template")          # template / pdf
    template_id     = Column(Integer, ForeignKey("sign_templates.id", ondelete="SET NULL"), nullable=True)
    template_version = Column(Integer, nullable=True)
    starter         = Column(String(40), nullable=True)
    html            = Column(Text, nullable=True)                 # template: the text with the fields filled
    fields          = Column(JSON, nullable=False, default=dict)  # the values typed in for the fields
    original_file   = Column(String(200), nullable=True)          # pdf: the uploaded PDF (stored encrypted)
    original_name   = Column(String(200), nullable=True)
    estamp_file     = Column(String(200), nullable=True)          # an e-stamp certificate put in front
    doc_file        = Column(String(200), nullable=True)          # the PDF as the signers see it (made on send)
    doc_sha256      = Column(String(64), nullable=True)
    pages           = Column(Integer, nullable=True)
    order           = Column(String(10), nullable=False, default="sequential")       # sequential / parallel
    status          = Column(String(15), nullable=False, default="draft", index=True)
    message         = Column(String(500), nullable=True)
    expires_at      = Column(DateTime, nullable=True)
    expires_days    = Column(Integer, nullable=False, default=14)
    signer_download = Column(Boolean, nullable=False, default=True)
    final_file      = Column(String(200), nullable=True)
    final_sha256    = Column(String(64), nullable=True, index=True)
    sealed          = Column(Boolean, nullable=True)
    batch           = Column(String(20), nullable=True, index=True)   # "send to many": the requests made together
    created_by      = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)
    sent_at         = Column(DateTime, nullable=True)
    completed_at    = Column(DateTime, nullable=True)
    cancelled_at    = Column(DateTime, nullable=True)
    cancel_reason   = Column(String(300), nullable=True)
    restricted      = Column(Boolean, nullable=False, default=False)  # Phase 5: a joiner's restricted form
    signer_fields   = Column(JSON, nullable=True)                     # Phase 5: the template's, as sent

    signers = relationship("SignSigner", back_populates="request", order_by="SignSigner.position",
                           cascade="all, delete-orphan")
    events  = relationship("SignEvent", back_populates="request", order_by="SignEvent.id",
                           cascade="all, delete-orphan")
    creator = relationship("Employee", foreign_keys=[created_by])

    @property
    def number(self) -> str:
        return f"SR-{self.id:04d}"


class SignSigner(Base):
    __tablename__ = "sign_signers"

    id            = Column(Integer, primary_key=True, index=True)
    request_id    = Column(Integer, ForeignKey("sign_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    position      = Column(Integer, nullable=False, default=1)
    role          = Column(String(10), nullable=False, default="signer")      # signer / company / copy
    party         = Column(String(10), nullable=False, default="outside")     # employee / candidate / payee / outside
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    candidate_id  = Column(Integer, ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True, index=True)
    payee_id      = Column(Integer, ForeignKey("payees.id", ondelete="SET NULL"), nullable=True, index=True)
    name          = Column(String(120), nullable=False)
    phone         = Column(String(20), nullable=True)
    email         = Column(String(120), nullable=True)
    language      = Column(String(5), nullable=False, default="en")
    status        = Column(String(10), nullable=False, default="pending")     # pending / waiting / signed / declined / replaced
    boxes         = Column(JSON, nullable=False, default=list)                # [{page, x, y, w, h}] as fractions of the page
    typed_name    = Column(String(120), nullable=True)
    drawing_file  = Column(String(200), nullable=True)
    verified_by   = Column(String(20), nullable=True)                         # code_phone / code_email / sign_in / none
    verified_at   = Column(DateTime, nullable=True)
    ip            = Column(String(64), nullable=True)
    agent         = Column(String(300), nullable=True)
    signed_at     = Column(DateTime, nullable=True)
    decline_reason = Column(String(500), nullable=True)
    notified_at   = Column(DateTime, nullable=True)
    reminded_at   = Column(DateTime, nullable=True)
    answers       = Column(JSON, nullable=True)                               # Phase 5: what the signer filled in

    request   = relationship("SignRequest", back_populates="signers")
    employee  = relationship("Employee", foreign_keys=[employee_id])
    links     = relationship("SignLink", back_populates="signer", cascade="all, delete-orphan")


class SignLink(Base):
    __tablename__ = "sign_links"

    id             = Column(Integer, primary_key=True, index=True)
    signer_id      = Column(Integer, ForeignKey("sign_signers.id", ondelete="CASCADE"), nullable=False, index=True)
    token_sha256   = Column(String(64), nullable=False, unique=True)
    token_sealed   = Column(Text, nullable=True)
    expires_at     = Column(DateTime, nullable=False)
    revoked_at     = Column(DateTime, nullable=True)
    opened_at      = Column(DateTime, nullable=True)
    otp_sha256     = Column(String(64), nullable=True)
    otp_expires_at = Column(DateTime, nullable=True)
    otp_sent_at    = Column(DateTime, nullable=True)
    otp_sends      = Column(JSON, nullable=False, default=list)
    otp_fails      = Column(Integer, nullable=False, default=0)
    otp_channel    = Column(String(10), nullable=True)                         # phone / email
    locked_until   = Column(DateTime, nullable=True)
    verified_at    = Column(DateTime, nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)

    signer = relationship("SignSigner", back_populates="links")


class SignEvent(Base):
    __tablename__ = "sign_events"

    id         = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("sign_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    signer_id  = Column(Integer, ForeignKey("sign_signers.id", ondelete="SET NULL"), nullable=True)
    kind       = Column(String(20), nullable=False)
    at         = Column(DateTime, nullable=False, default=datetime.utcnow)
    by         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    ip         = Column(String(64), nullable=True)
    agent      = Column(String(300), nullable=True)
    detail     = Column(String(500), nullable=True)

    request = relationship("SignRequest", back_populates="events")
