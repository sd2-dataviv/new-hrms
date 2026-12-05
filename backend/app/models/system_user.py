"""Roadmap 20: the system root (super user) and "set your password" links.

system_users     the people who run the installation: they create companies (legal entities),
                 factories (sites) and the Admins (HR Heads) of those companies. Not employees:
                 never in lists, headcount, attendance, payroll, reports or the AI assistant, and
                 they see no employee data. Sign-in: password + a code to their email (or the
                 authenticator app, when set up) every time.
password_links   one "set your password" link (an invitation, or a new link asked for after one
                 expired) for an employee or a system user. Only the SHA-256 of the token is kept;
                 valid 2 days, works once; a new link ends the old ones.
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base


class SystemUser(Base):
    __tablename__ = "system_users"

    id                  = Column(Integer, primary_key=True, index=True)
    name                = Column(String(120), nullable=False)
    email               = Column(String(120), nullable=False, unique=True, index=True)
    hashed_password     = Column(String(255), nullable=False)
    is_active           = Column(Boolean, nullable=False, default=True)
    password_pending_at = Column(DateTime, nullable=True)      # invited: no password yet
    # 2-step: a code to the email (always available) or the authenticator app (when set up)
    mfa_secret          = Column(Text, nullable=True)          # sealed with secretbox
    mfa_last_step       = Column(Integer, nullable=True)
    code_hash           = Column(String(64), nullable=True)    # the email code waiting to be typed
    code_expires_at     = Column(DateTime, nullable=True)
    code_sent_at        = Column(DateTime, nullable=True)
    code_tries          = Column(Integer, nullable=False, default=0)
    failed_count        = Column(Integer, nullable=False, default=0)
    locked_until        = Column(DateTime, nullable=True)
    last_login_at       = Column(DateTime, nullable=True)
    last_login_ip       = Column(String(45), nullable=True)
    created_by          = Column(Integer, ForeignKey("system_users.id", ondelete="SET NULL"), nullable=True)
    created_at          = Column(DateTime, nullable=False, default=datetime.utcnow)


class PasswordLink(Base):
    __tablename__ = "password_links"

    id            = Column(Integer, primary_key=True, index=True)
    subject       = Column(String(10), nullable=False)         # employee / system
    subject_id    = Column(Integer, nullable=False, index=True)
    token_hash    = Column(String(64), nullable=False, unique=True)
    purpose       = Column(String(10), nullable=False)         # invite / new_link
    sent_to       = Column(String(120), nullable=True)
    emailed       = Column(Boolean, nullable=False, default=False)
    ip_address    = Column(String(45), nullable=True)          # who asked (a new link), for the limits
    base_url      = Column(String(200), nullable=True)         # the app address the link was made for
    expires_at    = Column(DateTime, nullable=False)
    used_at       = Column(DateTime, nullable=True)
    created_by_system   = Column(Integer, ForeignKey("system_users.id", ondelete="SET NULL"), nullable=True)
    created_by_employee = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
