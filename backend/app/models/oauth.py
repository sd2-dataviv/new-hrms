"""AI-3 (2026-11-26): outside AI apps (Claude, ChatGPT, Cursor ...) sign in to /mcp with OAuth 2.1.

Tokens, codes and request ids are kept only as sha256 hashes; a client's secret is sealed (secretbox).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String

from app.core.database import Base


class OAuthClient(Base):
    """An app that registered itself (RFC 7591). Nobody can sign in with it until HR approves it."""
    __tablename__ = "oauth_clients"

    id            = Column(String(64), primary_key=True)                     # client_id
    name          = Column(String(120), nullable=False)
    info          = Column(JSON, nullable=False, default=dict)               # its registration, without the secret
    secret_sealed = Column(String(500), nullable=True)
    status        = Column(String(12), nullable=False, default="pending")    # pending / approved / blocked
    allow_write   = Column(Boolean, nullable=False, default=False)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    decided_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    decided_at    = Column(DateTime, nullable=True)
    last_used_at  = Column(DateTime, nullable=True)


class OAuthRequest(Base):
    """An /authorize call waiting for the person's Allow on the consent page (10 min)."""
    __tablename__ = "oauth_requests"

    id_hash      = Column(String(64), primary_key=True)
    client_id    = Column(String(64), ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False, index=True)
    params       = Column(JSON, nullable=False)       # scopes, code_challenge, redirect_uri, state, resource
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at   = Column(DateTime, nullable=False)
    done_at      = Column(DateTime, nullable=True)


class OAuthGrant(Base):
    """One person's Allow for one app: a "connected app". Revoking it ends all its tokens."""
    __tablename__ = "oauth_grants"

    id           = Column(Integer, primary_key=True)
    client_id    = Column(String(64), ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id  = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    scopes       = Column(JSON, nullable=False, default=list)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at   = Column(DateTime, nullable=True)
    revoked_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    revoke_reason = Column(String(40), nullable=True)


class OAuthToken(Base):
    """An authorization code, access token or refresh token of a grant."""
    __tablename__ = "oauth_tokens"

    token_hash   = Column(String(64), primary_key=True)
    kind         = Column(String(8), nullable=False)                         # code / access / refresh
    grant_id     = Column(Integer, ForeignKey("oauth_grants.id", ondelete="CASCADE"), nullable=False, index=True)
    data         = Column(JSON, nullable=False, default=dict)                # code: challenge, redirect_uri ...
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at   = Column(DateTime, nullable=False)
    used_at      = Column(DateTime, nullable=True)                           # code exchanged / refresh rotated
