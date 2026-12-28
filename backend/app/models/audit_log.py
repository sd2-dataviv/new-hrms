import hashlib
import json
import time
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, JSON, String, event, text
from sqlalchemy.orm import object_session, relationship

from app.core.database import Base

# status values
STATUS_SUCCESS = "success"
STATUS_FAILURE = "failure"

# §78 H (ADR 0019): the row hash chain
GENESIS = "0" * 64              # the first chained row's prev_hash (only one row can have it)
CHAIN_LOCK = 7801780178         # PostgreSQL advisory lock key for the chain head
LOCK_WAIT = 2.0                 # seconds of bounded retry for the lock; never a blocking wait
_HEAD = "audit_chain_head"      # session.info: (transaction, head) for several rows in one flush


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("uq_audit_logs_prev_hash", "prev_hash", unique=True,          # §78 H: a fork fails
                            postgresql_where=text("prev_hash IS NOT NULL"), sqlite_where=text("prev_hash IS NOT NULL")),)

    id           = Column(Integer, primary_key=True, index=True)
    performed_by = Column(Integer, ForeignKey("employees.id"), nullable=True)
    # Roadmap 20: done by a system root (performed_by is then null)
    system_user_id = Column(Integer, ForeignKey("system_users.id", ondelete="SET NULL"), nullable=True, index=True)
    action       = Column(String(100), nullable=False, index=True)
    details      = Column(JSON, nullable=True)
    timestamp    = Column(DateTime, default=datetime.utcnow, index=True)

     
    ip_address   = Column(String(45), nullable=True)    # 45 = max INET6_ADDRSTRLEN
    user_agent   = Column(String(400), nullable=True)

    
    status       = Column(String(20), default=STATUS_SUCCESS, nullable=False, index=True)

  
    resource_type = Column(String(50), nullable=True, index=True)
    resource_id   = Column(String(50), nullable=True)

    prev_hash     = Column(String(64), nullable=True)   # §78 H: the previous chained row's row_hash
    row_hash      = Column(String(64), nullable=True)   # sha256(prev_hash | the row)

    actor = relationship("Employee", foreign_keys=[performed_by])


class AuditChainAnchor(Base):
    """§78 H: a retention trim of old audit rows, so the chain still verifies (append-only, like audit_logs)."""
    __tablename__ = "audit_chain_anchors"

    id             = Column(Integer, primary_key=True)
    trimmed_before = Column(DateTime, nullable=False)              # rows older than this went (held people's stayed)
    rows           = Column(Integer, nullable=False, default=0)
    links          = Column(JSON, nullable=False, default=list)    # [[row id, prev_hash]]: kept rows whose previous went
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


def normal_details(value):
    """The details as the JSON column stores and returns them (a value JSON can't hold becomes text)."""
    if value is None:
        return None
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError):
        return json.loads(json.dumps(value, default=str))


def canonical(row) -> str:
    """What a row's hash covers, in a fixed order: an AuditLog or a query row with the same names."""
    ts = row.timestamp
    body = [ts.isoformat() if ts else None, row.performed_by, row.system_user_id, row.action, row.details,
            row.ip_address, row.user_agent, row.status, row.resource_type, row.resource_id]
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def chain_hash(prev: str, row) -> str:
    return hashlib.sha256(f"{prev}|{canonical(row)}".encode("utf-8")).hexdigest()


@event.listens_for(AuditLog.user_agent, "set", retval=True)
def _cut_agent(target, value, oldvalue, initiator):
    """A user agent past 400 characters failed the insert on PostgreSQL and lost the caller's work (§78 H)."""
    return value[:400] if isinstance(value, str) else value


@event.listens_for(AuditLog.ip_address, "set", retval=True)
def _cut_ip(target, value, oldvalue, initiator):
    return value[:45] if isinstance(value, str) else value


def _chain_head(connection) -> str | None:
    """The newest chained row's hash (GENESIS before the first one); None when the chain lock stayed busy."""
    if connection.dialect.name == "postgresql":
        deadline = time.monotonic() + LOCK_WAIT
        while not connection.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": CHAIN_LOCK}).scalar():
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.02)
    head = connection.execute(text("SELECT row_hash FROM audit_logs WHERE row_hash IS NOT NULL "
                                   "ORDER BY id DESC LIMIT 1")).scalar()
    return head or GENESIS


@event.listens_for(AuditLog, "before_insert")
def _chain(mapper, connection, target):
    """§78 H: every new row stores the previous chained row's hash and its own; the lock (PostgreSQL) is held to
    the end of the transaction, so rows of one transaction follow each other. No lock in time: written unchained."""
    if target.timestamp is None:
        target.timestamp = datetime.utcnow()
    elif target.timestamp.tzinfo is not None:
        target.timestamp = target.timestamp.astimezone(timezone.utc).replace(tzinfo=None)
    if target.status is None:
        target.status = STATUS_SUCCESS
    if target.resource_id is not None and not isinstance(target.resource_id, str):
        target.resource_id = str(target.resource_id)
    if target.prev_hash or target.row_hash:
        return
    try:
        target.details = normal_details(target.details)
    except (TypeError, ValueError):
        return                                         # the insert itself reports it
    sess = object_session(target)
    tx = connection.get_nested_transaction() or connection.get_transaction()
    held = sess.info.get(_HEAD) if sess is not None else None
    prev = held[1] if held is not None and held[0] is tx else _chain_head(connection)
    if sess is not None:
        sess.info[_HEAD] = (tx, None)
    if prev is None:
        return
    target.prev_hash, target.row_hash = prev, chain_hash(prev, target)
    if sess is not None:
        sess.info[_HEAD] = (tx, target.row_hash)
