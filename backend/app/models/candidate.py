"""
Phase 11 B: selected candidates and their offers.

  Candidate       a person HR has selected, with where they will work and what they will
                  be paid; selected -> offered -> accepted / declined / expired ->
                  preboarding -> ready -> hired (or dropped, with a reason)
  Offer           one offer letter (a new version replaces the old): sent as a link,
                  accepted with an OTP and the typed full name; the signed PDF carries an
                  audit page (name, time, IP, phone, SHA-256 of the letter)
  CandidateLink   a link a candidate opens without a login: a random token (only its
                  SHA-256 is kept), one purpose, an expiry, and an OTP to the phone
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

CANDIDATE_STATUSES = ("selected", "offered", "accepted", "declined", "expired", "preboarding", "ready", "hired",
                      "dropped")
OPEN_STATUSES = ("selected", "offered", "accepted", "preboarding", "ready")      # still on the way in
SOURCES = ("walk_in", "referral", "agency", "portal", "campus", "internship", "other")   # internship: "offer a job"
TRACKS = ("intern", "apprentice")
OFFER_STATUSES = ("draft", "sent", "accepted", "declined", "expired", "withdrawn")


class Candidate(Base):
    __tablename__ = "candidates"

    id                   = Column(Integer, primary_key=True, index=True)
    name                 = Column(String(120), nullable=False)
    phone                = Column(String(20), nullable=False, index=True)
    email                = Column(String(120), nullable=True, index=True)
    location_id          = Column(Integer, ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False, index=True)
    department           = Column(String(100), nullable=True)
    designation          = Column(String(100), nullable=False)
    reporting_manager_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    shift_id             = Column(Integer, ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True)
    line_id              = Column(Integer, ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True)
    employment_type      = Column(String(20), nullable=False, default="full_time")
    grade_id             = Column(Integer, ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True)  # Phase 5
    pay_basis            = Column(String(10), nullable=False, default="monthly")       # monthly / daily / hourly / piece
    monthly_salary       = Column(Float, nullable=True)
    pay_rate             = Column(Float, nullable=True)                                  # per day / hour
    # Roadmap 26 D: offered as a CTC on a salary structure (monthly_salary is then the monthly gross)
    salary_structure_id  = Column(Integer, ForeignKey("salary_structures.id", ondelete="SET NULL"), nullable=True)
    ctc_annual           = Column(Float, nullable=True)
    joining_date         = Column(Date, nullable=False)
    source               = Column(String(20), nullable=False, default="walk_in")
    referred_by_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    agency_id            = Column(Integer, ForeignKey("agencies.id", ondelete="SET NULL"), nullable=True)
    rejoin_of_id         = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    language             = Column(String(5), nullable=False, default="en")
    # an intern / apprentice joiner (employment_type "intern"): their internship, made on Day 1
    internship_track     = Column(String(20), nullable=True)                           # intern / apprentice
    internship_end       = Column(Date, nullable=True)
    mentor_id            = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    college              = Column(JSON, nullable=True)        # {name, course, coordinator_name, coordinator_email}
    status               = Column(String(20), nullable=False, default="selected", index=True)
    drop_reason          = Column(String(300), nullable=True)
    notes                = Column(Text, nullable=True)
    employee_id          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)   # once hired
    created_by           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at           = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at           = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    manager    = relationship("Employee", foreign_keys=[reporting_manager_id])
    referred_by = relationship("Employee", foreign_keys=[referred_by_id])
    mentor     = relationship("Employee", foreign_keys=[mentor_id])
    rejoin_of  = relationship("Employee", foreign_keys=[rejoin_of_id])
    location   = relationship("Location")
    offers     = relationship("Offer", back_populates="candidate", cascade="all, delete-orphan", order_by="Offer.id")


class Offer(Base):
    __tablename__ = "offers"

    id             = Column(Integer, primary_key=True, index=True)
    candidate_id   = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    kind           = Column(String(20), nullable=False, default="offer")   # offer / appointment (Phase 11 C)
    version        = Column(Integer, nullable=False, default=1)
    status         = Column(String(20), nullable=False, default="draft", index=True)
    terms          = Column(JSON, nullable=False, default=dict)       # designation, pay, joining date, as offered
    html           = Column(Text, nullable=False)                     # the letter as the candidate reads it
    html_sha256    = Column(String(64), nullable=False)
    note           = Column(String(500), nullable=True)
    expires_at     = Column(DateTime, nullable=False)
    sent_at        = Column(DateTime, nullable=True)
    sent_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at     = Column(DateTime, nullable=True)
    decline_reason = Column(String(500), nullable=True)
    signature      = Column(JSON, nullable=True)                      # name typed, time, IP, agent, phone, OTP time
    pdf_file       = Column(String(200), nullable=True)               # the signed PDF (stored_documents/offers)
    pdf_sha256     = Column(String(64), nullable=True)
    created_by     = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)

    candidate = relationship("Candidate", back_populates="offers")


class CandidateLink(Base):
    __tablename__ = "candidate_links"

    id            = Column(Integer, primary_key=True, index=True)
    candidate_id  = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose       = Column(String(20), nullable=False)               # offer / preboarding
    offer_id      = Column(Integer, ForeignKey("offers.id", ondelete="CASCADE"), nullable=True)
    token_sha256  = Column(String(64), nullable=False, unique=True, index=True)
    token_sealed  = Column(String(300), nullable=True)              # the token, encrypted: HR can show the link again
    expires_at    = Column(DateTime, nullable=False)
    revoked_at    = Column(DateTime, nullable=True)
    otp_sha256    = Column(String(64), nullable=True)
    otp_expires_at = Column(DateTime, nullable=True)
    otp_sent_at   = Column(DateTime, nullable=True)
    otp_sends     = Column(JSON, nullable=False, default=list)       # send times in the last hour
    otp_fails     = Column(Integer, nullable=False, default=0)
    locked_until  = Column(DateTime, nullable=True)
    verified_at   = Column(DateTime, nullable=True)
    opened_at     = Column(DateTime, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    candidate = relationship("Candidate")
    offer     = relationship("Offer")


__all__ = ["Candidate", "Offer", "CandidateLink", "CANDIDATE_STATUSES", "OPEN_STATUSES", "SOURCES", "OFFER_STATUSES"]
