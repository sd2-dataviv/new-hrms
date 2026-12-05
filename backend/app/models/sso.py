"""
Phase 17 B: single sign-on (OIDC) and SCIM 2.0 provisioning.

  SsoProvider     an OpenID Connect provider HR set up (Microsoft Entra ID, Google Workspace,
                  Okta or any OIDC issuer); the client secret is sealed with secretbox
  SsoLoginState   one sign-in in flight: state, nonce and the PKCE verifier, for 10 minutes,
                  used once
  SsoIdentity     who signed in through which provider (the provider's `sub`), so
                  "password sign-in off for SSO users" knows who those users are
  ScimLink        an employee managed by an identity provider through SCIM: its externalId,
                  the key that manages it and, when the provider deactivated the person,
                  blocked_at: sign-in is refused until the provider reactivates them
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.core.database import Base

PROVIDER_KINDS = ("entra", "google", "okta", "generic")


class SsoProvider(Base):
    __tablename__ = "sso_providers"

    id                = Column(Integer, primary_key=True, index=True)
    name              = Column(String(80), nullable=False)                 # the button: "Sign in with <name>"
    kind              = Column(String(10), nullable=False, default="generic")
    issuer            = Column(String(300), nullable=False)
    client_id         = Column(String(300), nullable=False)
    client_secret_enc = Column(Text, nullable=True)                        # secretbox-sealed; never sent back
    scopes            = Column(String(300), nullable=False, default="openid email profile")
    allowed_domains   = Column(JSON, nullable=False, default=list)          # ["company.com"]; [] = any domain
    password_off      = Column(Boolean, nullable=False, default=False)     # password sign-in off for SSO users
    is_active         = Column(Boolean, nullable=False, default=True)
    created_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at        = Column(DateTime, nullable=True)
    last_test_at      = Column(DateTime, nullable=True)
    last_test_ok      = Column(Boolean, nullable=True)
    last_test_message = Column(String(300), nullable=True)


class SsoLoginState(Base):
    __tablename__ = "sso_login_states"

    id            = Column(Integer, primary_key=True, index=True)
    state         = Column(String(64), nullable=False, unique=True, index=True)
    nonce         = Column(String(64), nullable=False)
    code_verifier = Column(String(128), nullable=False)
    provider_id   = Column(Integer, ForeignKey("sso_providers.id", ondelete="CASCADE"), nullable=False)
    redirect_uri  = Column(String(400), nullable=False)
    next_path     = Column(String(200), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at    = Column(DateTime, nullable=False)
    used_at       = Column(DateTime, nullable=True)
    # roadmap 22: the SHA-256 of the random cookie the starting browser got; the callback needs it
    browser_hash  = Column(String(64), nullable=True)


class SsoIdentity(Base):
    __tablename__ = "sso_identities"
    __table_args__ = (UniqueConstraint("provider_id", "subject", name="uq_sso_identity_subject"),)

    id            = Column(Integer, primary_key=True, index=True)
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_id   = Column(Integer, ForeignKey("sso_providers.id", ondelete="CASCADE"), nullable=False)
    subject       = Column(String(255), nullable=False)
    email         = Column(String(200), nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)


class ScimLink(Base):
    __tablename__ = "scim_links"

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    external_id = Column(String(255), nullable=True, index=True)
    api_key_id  = Column(Integer, ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True)
    given_name  = Column(String(100), nullable=True)      # SCIM name parts (Employee has one name)
    family_name = Column(String(100), nullable=True)
    blocked_at  = Column(DateTime, nullable=True)         # deactivated by the identity provider
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at  = Column(DateTime, nullable=True)
