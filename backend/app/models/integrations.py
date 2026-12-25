"""
Phase 8 B: the client's other systems.

  ApiKey            a read-only key for the client's ERP (/api/v1/...): only its
                    SHA-256 is kept; the key is shown once
  Webhook           an address the HRMS POSTs events to, signed with its secret (sealed)
  WebhookDelivery   each event sent: the payload, the answer, the attempts; §66 phase 6: kept in the database
                    until delivered (retried for about a day), then a dead letter HR can replay or discard
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base

# Read scopes, then (Phase 8 D) write scopes: employees (no pay or role), punches, leave requests,
# then (Phase 17 B) "scim": the identity provider (Entra / Okta) provisioning people at /api/scim/v2
API_SCOPES = ("employees", "attendance", "payroll", "leaves", "employees_write", "punches_write", "leaves_write",
              "scim")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id           = Column(Integer, primary_key=True, index=True)
    name         = Column(String(100), nullable=False)
    prefix       = Column(String(16), nullable=False, unique=True, index=True)   # shown in lists
    key_hash     = Column(String(64), nullable=False)                            # sha256 of the whole key
    scopes       = Column(JSON, nullable=False, default=list)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at   = Column(DateTime, nullable=True)


class Webhook(Base):
    __tablename__ = "webhooks"

    id               = Column(Integer, primary_key=True, index=True)
    name             = Column(String(100), nullable=False)
    url              = Column(String(500), nullable=False)
    events           = Column(JSON, nullable=False, default=list)
    secret_enc       = Column(Text, nullable=False)                 # secretbox-sealed signing secret
    is_active        = Column(Boolean, nullable=False, default=True)
    created_by       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at       = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_status      = Column(String(40), nullable=True)            # "200", "timeout", ...
    last_delivery_at = Column(DateTime, nullable=True)
    failures         = Column(Integer, nullable=False, default=0)   # in a row


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id           = Column(Integer, primary_key=True, index=True)
    webhook_id   = Column(Integer, ForeignKey("webhooks.id", ondelete="CASCADE"), nullable=False, index=True)
    event        = Column(String(40), nullable=False)
    payload      = Column(JSON, nullable=False)
    ok           = Column(Boolean, nullable=True)                   # null while being sent
    status_code  = Column(Integer, nullable=True)
    error        = Column(String(300), nullable=True)
    attempts     = Column(Integer, nullable=False, default=0)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    delivered_at = Column(DateTime, nullable=True)
    # §66 phase 6: queued / sending (next_try_at = when a stuck send is picked again) / delivered / dead /
    # discarded / replayed (a new delivery, replay_of = the first one, was made from it)
    state          = Column(String(10), nullable=False, default="queued", index=True)
    next_try_at    = Column(DateTime, nullable=True, index=True)
    dead_at        = Column(DateTime, nullable=True)
    discarded_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    discard_reason = Column(String(300), nullable=True)
    replay_of      = Column(Integer, ForeignKey("webhook_deliveries.id", ondelete="SET NULL"), nullable=True)


class ChatChannel(Base):
    """Roadmap 28 P: a Slack / Teams channel's incoming-webhook address (sealed) and the events it gets."""
    __tablename__ = "chat_channels"

    id           = Column(Integer, primary_key=True, index=True)
    kind         = Column(String(10), nullable=False)               # slack / teams
    name         = Column(String(100), nullable=False)
    url_sealed   = Column(Text, nullable=False)
    events       = Column(JSON, nullable=False, default=list)
    is_active    = Column(Boolean, nullable=False, default=True)
    failures     = Column(Integer, nullable=False, default=0)
    last_status  = Column(String(40), nullable=True)
    last_sent_at = Column(DateTime, nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)


class Connector(Base):
    """Roadmap 28 P: an accounting app the journal is posted to (Zoho Books / QuickBooks / Tally): its settings,
    the client's OAuth app (secret sealed) and the tokens (sealed)."""
    __tablename__ = "connectors"

    id                   = Column(Integer, primary_key=True, index=True)
    kind                 = Column(String(12), nullable=False)
    name                 = Column(String(100), nullable=True)
    entity_id            = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True)
    settings             = Column(JSON, nullable=False, default=dict)
    client_id            = Column(String(200), nullable=True)
    client_secret_sealed = Column(Text, nullable=True)
    refresh_token_sealed = Column(Text, nullable=True)
    access_token_sealed  = Column(Text, nullable=True)
    access_expires_at    = Column(DateTime, nullable=True)
    refresh_expires_at   = Column(DateTime, nullable=True)
    status               = Column(String(10), nullable=False, default="draft")      # draft / connected
    last_sync_at         = Column(DateTime, nullable=True)
    last_error           = Column(String(500), nullable=True)
    created_by           = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at           = Column(DateTime, nullable=False, default=datetime.utcnow)


class LedgerMap(Base):
    """Roadmap 28 P: one of our journal's ledgers -> an account in the connected app."""
    __tablename__ = "ledger_maps"

    id           = Column(Integer, primary_key=True, index=True)
    connector_id = Column(Integer, ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True)
    ledger_key   = Column(String(30), nullable=False)
    account_id   = Column(String(60), nullable=False)
    account_name = Column(String(150), nullable=True)


class ConnectorRun(Base):
    """Roadmap 28 P: a month's journal posted (or refused): their reference, the error in words."""
    __tablename__ = "connector_runs"

    id           = Column(Integer, primary_key=True, index=True)
    connector_id = Column(Integer, ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_id    = Column(Integer, ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True)
    year         = Column(Integer, nullable=False)
    month        = Column(Integer, nullable=False)
    status       = Column(String(10), nullable=False, default="error")     # posted / replaced / error
    digest       = Column(String(64), nullable=True)
    their_ref    = Column(String(80), nullable=True)
    their_token  = Column(String(20), nullable=True)                       # QuickBooks' SyncToken
    totals       = Column(JSON, nullable=True)
    error        = Column(String(500), nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)

