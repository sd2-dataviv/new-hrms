"""OTP sign-in and "Forgot password" (roadmap §17): the one-time codes.

One row per code asked for, also for a login that matches nobody (then no message goes out and
nobody can use the code), so the gap, the hourly limits and the answers are the same whether or
not an account exists. The code itself is never stored: only an HMAC of it.

  login_key     what was typed, normalised (an E.164-ish phone, a lower-case email, an employee code)
  employee_ids  ",12,34,": the people the code may sign in (a shared phone has several); empty when
                the login matched nobody (or nobody allowed to use codes)
  target        where it went: an E.164 phone or an email (normalised); null when nothing was sent
  email_to      roadmap 18: the email that ALSO got a code (its own code: email_hash), all channels at once
  purpose       login / reset (17); mfa (2-step code), register (new account), verify (my email / phone) (18)
  used_at       the right code was given (or a newer code replaced it)
  employee_id   who finally used it (signed in, or set a new password)
  finished_at   the session was issued / the password was set: nothing more can come of this code
"""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String

from app.core.database import Base


class LoginCode(Base):
    __tablename__ = "login_codes"
    __table_args__ = (
        Index("ix_login_codes_key_created", "login_key", "created_at"),
        Index("ix_login_codes_ip_created", "ip_address", "created_at"),
    )

    id           = Column(Integer, primary_key=True)
    purpose      = Column(String(10), nullable=False)          # login / reset
    login_key    = Column(String(120), nullable=False)
    employee_ids = Column(String(400), nullable=False, default="")
    target       = Column(String(120), nullable=True)
    channel      = Column(String(10), nullable=True)           # whatsapp / sms / both (WhatsApp AND SMS, roadmap 19) / email; null = not sent
    code_hash    = Column(String(64), nullable=False)
    # Roadmap 18 B: a code to the email AS WELL (all channels at once) is a different code, so a right
    # one says which address the person has (and verifies that one)
    email_to     = Column(String(120), nullable=True)
    email_hash   = Column(String(64), nullable=True)
    tries        = Column(Integer, nullable=False, default=0)
    ip_address   = Column(String(45), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    expires_at   = Column(DateTime, nullable=False)
    used_at      = Column(DateTime, nullable=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    finished_at  = Column(DateTime, nullable=True)

    def people(self) -> list[int]:
        return [int(x) for x in (self.employee_ids or "").split(",") if x.strip().isdigit()]
