"""
WhatsApp / SMS messages to employees (Phase 7 B). Each message sent (or, in
test mode, only recorded) is a MessageLog row; the provider settings live in
app_settings (services/messaging.py).
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


class MessageLog(Base):
    __tablename__ = "message_logs"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=True, index=True)  # Phase 11 B
    channel     = Column(String(10), nullable=False)          # whatsapp / sms
    to          = Column(String(254), nullable=False)         # E.164, e.g. +919876543210, or an email
    event       = Column(String(30), nullable=False)          # payslip_ready, leave_approved, ..., test
    language    = Column(String(5), nullable=False, default="en")
    template    = Column(String(80), nullable=True)           # the WhatsApp template used
    body        = Column(Text, nullable=False)                # the text (what an SMS says; the template's text)
    status      = Column(String(10), nullable=False, default="queued")   # queued / sent / failed / test / skipped
    provider    = Column(String(10), nullable=False)          # test / meta / twilio
    provider_id = Column(String(100), nullable=True, index=True)   # the provider's message id
    error       = Column(String(300), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    sent_at     = Column(DateTime, nullable=True)
    direction   = Column(String(3), nullable=False, default="out")   # 28 L: out / in (a worker's message)

    employee = relationship("Employee")


class WaSession(Base):
    """28 L: one WhatsApp self-service conversation: the step it is on and the answers so far."""
    __tablename__ = "wa_sessions"

    id          = Column(Integer, primary_key=True, index=True)
    phone       = Column(String(20), nullable=False, unique=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    step        = Column(String(30), nullable=True)
    data        = Column(JSON, nullable=False, default=dict)
    expires_at  = Column(DateTime, nullable=True)
    updated_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
