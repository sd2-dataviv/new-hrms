from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class RefreshToken(Base):
    """A single issued refresh token.

    The raw token is NEVER stored — only its SHA-256 hash. A database leak
    therefore yields nothing usable, the same reasoning that applies to
    password hashes.

    Tokens are rotated on every use: refreshing revokes the presented token and
    issues a new one. `replaced_by` chains them into a family so that if an old
    token is replayed (a sign it was stolen), the whole family can be revoked.
    """

    __tablename__ = "refresh_tokens"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    token_hash  = Column(String(64), nullable=False, unique=True, index=True)  # sha256 hex

    created_at  = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at  = Column(DateTime, nullable=False, index=True)
    revoked_at  = Column(DateTime, nullable=True)

    # Which token superseded this one (set on rotation).
    replaced_by = Column(Integer, ForeignKey("refresh_tokens.id"), nullable=True)

    # Context of issue — useful when a user asks "where am I signed in?"
    ip_address  = Column(String(45), nullable=True)
    user_agent  = Column(String(400), nullable=True)

    # Phase 17 A: "Where you're signed in". Copied to the successor on every
    # rotation, so one row is always the live end of one session.
    device       = Column(String(80), nullable=True)      # "Chrome on Android"
    country      = Column(String(2), nullable=True)       # CF-IPCountry, when a proxy sends it
    method       = Column(String(20), nullable=True)      # password, mfa, recovery, device, sso
    started_at   = Column(DateTime, nullable=True)        # when this session (the whole chain) began
    last_used_at = Column(DateTime, nullable=True)        # the last refresh (≈ last active)

    employee = relationship("Employee", foreign_keys=[employee_id])

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > datetime.utcnow()
