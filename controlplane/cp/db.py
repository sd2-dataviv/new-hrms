"""The control plane's own database (SQLite by default, Postgres with CP_DB_URL) and its migrations."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
                        create_engine, inspect, text)
from sqlalchemy.orm import declarative_base, sessionmaker

from cp import config

Base = declarative_base()


def now() -> datetime:
    return datetime.utcnow()


class Client(Base):
    __tablename__ = "clients"
    id = Column(Integer, primary_key=True)
    slug = Column(String(24), unique=True, nullable=False)
    company = Column(String(120), nullable=False)
    country = Column(String(2), nullable=False)
    region = Column(String(40))                     # India: the state (GST)
    tax_id = Column(String(40))                     # GSTIN / TRN of the client
    admin_name = Column(String(120), nullable=False)
    admin_email = Column(String(160), nullable=False)
    admin_phone = Column(String(20), nullable=False)
    port = Column(Integer, unique=True)
    status = Column(String(20), default="pending", nullable=False)   # pending provisioning ready failed stopped deleted
    step = Column(String(60))
    error = Column(Text)
    plan = Column(String(20), default="trial", nullable=False)
    wanted_plan = Column(String(20))
    period = Column(String(10), default="monthly", nullable=False)
    payment = Column(String(20), default="razorpay", nullable=False)  # razorpay / bank_transfer
    billing_state = Column(String(20), default="trial", nullable=False)
    operator_hold = Column(Boolean, default=False, nullable=False)
    trial_ends = Column(DateTime)
    period_end = Column(DateTime)
    tag = Column(String(80))
    prev_tag = Column(String(80))
    pilot = Column(Boolean, default=False, nullable=False)
    subscription_id = Column(String(40))
    pending_subscription_id = Column(String(40))
    pending_plan = Column(String(20))
    employees = Column(Integer)
    health = Column(JSON)
    health_at = Column(DateTime)
    invited_at = Column(DateTime)
    created_at = Column(DateTime, default=now, nullable=False)
    cancelled_at = Column(DateTime)
    deletion_due = Column(DateTime)
    deleted_at = Column(DateTime)


class ClientSecret(Base):
    __tablename__ = "client_secrets"
    __table_args__ = (UniqueConstraint("client_id", "name"),)
    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    name = Column(String(40), nullable=False)
    sealed = Column(Text, nullable=False)


class Signup(Base):
    __tablename__ = "signups"
    id = Column(String(64), primary_key=True)
    company = Column(String(120), nullable=False)
    country = Column(String(2), nullable=False)
    region = Column(String(40))
    tax_id = Column(String(40))
    admin_name = Column(String(120), nullable=False)
    email = Column(String(160), nullable=False)
    phone = Column(String(20), nullable=False)
    plan = Column(String(20), nullable=False)
    period = Column(String(10), nullable=False)
    email_hash = Column(String(64))
    phone_hash = Column(String(64))
    tries = Column(Integer, default=0, nullable=False)
    sent_at = Column(DateTime)
    expires_at = Column(DateTime)
    verified_at = Column(DateTime)
    client_id = Column(Integer, ForeignKey("clients.id"))
    created_at = Column(DateTime, default=now, nullable=False)


class Invoice(Base):
    __tablename__ = "invoices"
    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    number = Column(String(30), unique=True, nullable=False)
    issued_at = Column(DateTime, default=now, nullable=False)
    due_at = Column(DateTime, nullable=False)
    plan = Column(String(20), nullable=False)
    period = Column(String(10), nullable=False)
    currency = Column(String(3), nullable=False)
    subtotal = Column(Integer, nullable=False)       # minor units
    tax = Column(Integer, nullable=False)
    total = Column(Integer, nullable=False)
    tax_label = Column(String(40))
    tax_lines = Column(JSON)
    status = Column(String(10), default="issued", nullable=False)   # issued paid void
    method = Column(String(20), nullable=False)
    paid_at = Column(DateTime)
    paid_ref = Column(String(80))
    rzp_payment_id = Column(String(40), unique=True)


class UpdateLog(Base):
    __tablename__ = "update_log"
    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    at = Column(DateTime, default=now, nullable=False)
    from_tag = Column(String(80))
    to_tag = Column(String(80))
    result = Column(String(20), nullable=False)      # ok rolled_back failed aborted
    backup_set = Column(String(80))
    detail = Column(Text)


class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"))
    at = Column(DateTime, default=now, nullable=False)
    kind = Column(String(40), nullable=False)
    detail = Column(Text)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    id = Column(Integer, primary_key=True)
    event_id = Column(String(80), unique=True, nullable=False)
    kind = Column(String(60))
    at = Column(DateTime, default=now, nullable=False)


class RzpPlan(Base):
    __tablename__ = "rzp_plans"
    __table_args__ = (UniqueConstraint("code", "period", "currency", "amount"),)
    id = Column(Integer, primary_key=True)
    code = Column(String(20), nullable=False)
    period = Column(String(10), nullable=False)
    currency = Column(String(3), nullable=False)
    amount = Column(Integer, nullable=False)
    plan_id = Column(String(40), nullable=False)


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (UniqueConstraint("client_id", "key"),)
    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    key = Column(String(80), nullable=False)
    at = Column(DateTime, default=now, nullable=False)


class Meta(Base):
    __tablename__ = "cp_meta"
    key = Column(String(40), primary_key=True)
    value = Column(Text)


# the control plane's migrations: (version, what it does); create_all makes version 1
MIGRATIONS: list[tuple[int, str]] = []
VERSION = 1


def make_engine(url: str | None = None):
    url = url or config.settings.database_url
    if url.startswith("sqlite:///"):
        from pathlib import Path
        Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
    args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=args, future=True)


def migrate(engine) -> int:
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        row = conn.execute(text("select value from cp_meta where key = 'schema'")).first()
        have = int(row[0]) if row else 0
        if not row:
            conn.execute(text("insert into cp_meta (key, value) values ('schema', :v)"), {"v": str(VERSION)})
            return VERSION
        for version, sql in MIGRATIONS:
            if version > have:
                for stmt in filter(None, (s.strip() for s in sql.split(";"))):
                    conn.execute(text(stmt))
                conn.execute(text("update cp_meta set value = :v where key = 'schema'"), {"v": str(version)})
                have = version
    return have


engine = None
SessionLocal = None


def init(url: str | None = None):
    global engine, SessionLocal
    engine = make_engine(url)
    migrate(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return SessionLocal


def tables() -> list[str]:
    return inspect(engine).get_table_names()
