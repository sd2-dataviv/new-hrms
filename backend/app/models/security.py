"""Phase 17 A: sign-in security.

account_security    one row per person: their authenticator (MFA) secret, the failed-try
                    counter and lock, when the MFA requirement started for them (the
                    grace period) and when they last chose a password (optional expiry).
                    Kept apart from `employees` on purpose: none of it is HR data.
mfa_recovery_codes  the 10 single-use codes, stored hashed (shown once).
trusted_devices     "remember this device for 30 days": the browser keeps a signed token
                    naming one of these rows; deleting / revoking the row ends it.
login_events        every sign-in attempt (ok or not), for "your last 20 sign-ins", the
                    unusual-sign-in alert and HR's view.
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base


class AccountSecurity(Base):
    __tablename__ = "account_security"

    employee_id        = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True)
    mfa_secret         = Column(Text, nullable=True)         # base32, sealed with secretbox
    mfa_enabled_at     = Column(DateTime, nullable=True)
    mfa_pending_secret = Column(Text, nullable=True)         # during set-up, until the first code is right
    mfa_pending_at     = Column(DateTime, nullable=True)
    mfa_last_step      = Column(Integer, nullable=True)      # the last 30-second step accepted: no reuse
    mfa_required_since = Column(DateTime, nullable=True)     # the grace period starts here
    failed_count       = Column(Integer, nullable=False, default=0)
    last_failed_at     = Column(DateTime, nullable=True)
    locked_until       = Column(DateTime, nullable=True)
    password_changed_at = Column(DateTime, nullable=True)
    # Roadmap 18 A: the second way of two-step sign-in, a code to the verified email and phone
    code_mfa_at        = Column(DateTime, nullable=True)     # set up (null = not set up)
    mfa_default        = Column(String(10), nullable=True)   # app / code: asked first at sign-in
    updated_at        = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class RecoveryCode(Base):
    __tablename__ = "mfa_recovery_codes"

    id          = Column(Integer, primary_key=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    code_hash   = Column(String(64), nullable=False)
    used_at     = Column(DateTime, nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False)


class TrustedDevice(Base):
    __tablename__ = "trusted_devices"

    id           = Column(Integer, primary_key=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    label        = Column(String(80), nullable=True)        # "Chrome on Android"
    ip_address   = Column(String(45), nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at   = Column(DateTime, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at   = Column(DateTime, nullable=True)


class LoginEvent(Base):
    __tablename__ = "login_events"

    id          = Column(Integer, primary_key=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    login_id    = Column(String(100), nullable=True)         # the email or employee code typed
    ok          = Column(Boolean, nullable=False, default=False)
    reason      = Column(String(40), nullable=True)          # wrong_password, wrong_code, locked, ...
    method      = Column(String(20), nullable=True)          # password, mfa, recovery, device, sso
    ip_address  = Column(String(45), nullable=True)
    device      = Column(String(80), nullable=True)          # "Chrome on Windows"
    country     = Column(String(2), nullable=True)           # from CF-IPCountry when present
    unusual     = Column(Boolean, nullable=False, default=False)
    at          = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
