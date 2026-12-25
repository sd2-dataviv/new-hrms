"""
Roadmap §68: CCTV alerts for cash-handling and vault areas (the HRMS side; detection runs outside).

  CctvSource          a detection service: its secret (sealed), approved model versions, last seen
  CctvZone            a cash counter / vault / cash room at a site: purpose, owner, picture retention, hours
  CctvCamera          a camera as the source names it, in one zone (its site is the zone's)
  CctvCameraOutage    a camera offline (from heartbeats), for uptime
  CctvRule            per zone and event type: minimum confidence, severity, when, dedupe window
  CctvEvent           every event a source sent: alerted / merged / not_alerted (idempotency, tuning)
  CctvAlert           what security staff review: status, assignee, escalation, legal hold
  CctvEvidence        a snapshot: encrypted file, SHA-256 at receipt, removed after the zone's days
  CctvAction          every person's action on an alert (append-only)
  CctvEvidenceAccess  every view and export of a snapshot (append-only)
  CctvStaff           a person's CCTV role at a site: operator / supervisor
Only CctvStaff has an employee_id: company scope (services/org_scope.py) filters the rest by site or company.
"""
from datetime import datetime

from sqlalchemy import (JSON, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)

from app.core.database import Base

ZONE_KINDS = ("cash_counter", "vault", "cash_room", "other")
SEVERITIES = ("low", "medium", "high", "critical")
WHEN = ("always", "in_hours", "out_of_hours")
OUTCOMES = ("alerted", "merged", "not_alerted")
STATUSES = ("new", "acknowledged", "escalated", "resolved", "false_positive")
OPEN = ("new", "acknowledged", "escalated")
LEVELS = ("operator", "supervisor")


class CctvSource(Base):
    __tablename__ = "cctv_sources"

    id                = Column(Integer, primary_key=True, index=True)
    entity_id         = Column(Integer, ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=False, index=True)
    name              = Column(String(100), nullable=False)
    secret_enc        = Column(Text, nullable=False)                 # secretbox; shown once when made or rotated
    approved_versions = Column(JSON, nullable=False, default=list)  # empty: any model version
    is_active         = Column(Boolean, nullable=False, default=True)
    last_seen_at      = Column(DateTime, nullable=True)              # UTC
    last_error        = Column(String(300), nullable=True)
    refused_count     = Column(Integer, nullable=False, default=0)
    created_by        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at        = Column(DateTime, nullable=False, default=datetime.utcnow)


class CctvZone(Base):
    __tablename__ = "cctv_zones"
    __table_args__ = (UniqueConstraint("location_id", "code", name="uq_cctv_zone_code"),)

    id             = Column(Integer, primary_key=True, index=True)
    location_id    = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)
    code           = Column(String(30), nullable=False)
    name           = Column(String(100), nullable=False)
    kind           = Column(String(12), nullable=False, default="cash_counter")
    purpose        = Column(String(300), nullable=False)             # why it is watched (privacy)
    owner_id       = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    retention_days = Column(Integer, nullable=False, default=30)    # snapshots kept this long (open / held: longer)
    hours          = Column(JSON, nullable=True)                    # {"start": "09:00", "end": "18:00", "days": [0..6]}
    is_active      = Column(Boolean, nullable=False, default=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class CctvCamera(Base):
    __tablename__ = "cctv_cameras"
    __table_args__ = (UniqueConstraint("source_id", "source_ref", name="uq_cctv_camera_ref"),)

    id            = Column(Integer, primary_key=True, index=True)
    source_id     = Column(Integer, ForeignKey("cctv_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    source_ref    = Column(String(100), nullable=False)             # the camera's name on the detection source
    zone_id       = Column(Integer, ForeignKey("cctv_zones.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)  # = zone's
    name          = Column(String(100), nullable=False)
    vms_channel   = Column(String(100), nullable=True)
    state         = Column(String(14), nullable=True)               # online / offline / error (heartbeat)
    last_error    = Column(String(300), nullable=True)
    last_seen_at  = Column(DateTime, nullable=True)                 # UTC: last heartbeat or event
    offline_since = Column(DateTime, nullable=True)
    noisy_since   = Column(DateTime, nullable=True)                 # rate limit reached (supervisors told once)
    is_active     = Column(Boolean, nullable=False, default=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)


class CctvCameraOutage(Base):
    __tablename__ = "cctv_camera_outages"

    id          = Column(Integer, primary_key=True, index=True)
    camera_id   = Column(Integer, ForeignKey("cctv_cameras.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)
    started_at  = Column(DateTime, nullable=False)
    ended_at    = Column(DateTime, nullable=True)


class CctvRule(Base):
    __tablename__ = "cctv_rules"
    __table_args__ = (UniqueConstraint("zone_id", "event_type", name="uq_cctv_rule_type"),)

    id             = Column(Integer, primary_key=True, index=True)
    zone_id        = Column(Integer, ForeignKey("cctv_zones.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id    = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)  # = zone's
    event_type     = Column(String(40), nullable=False)             # the client's code, e.g. cash_unattended
    label          = Column(String(100), nullable=False)
    min_confidence = Column(Float, nullable=False, default=0.6)
    severity       = Column(String(8), nullable=False, default="high")
    when           = Column(String(12), nullable=False, default="always")
    dedupe_minutes = Column(Integer, nullable=False, default=10)
    is_active      = Column(Boolean, nullable=False, default=True)
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)


class CctvAlert(Base):
    __tablename__ = "cctv_alerts"
    __table_args__ = (Index("ix_cctv_alerts_site_status", "location_id", "status", "occurred_at"),
                      Index("ix_cctv_alerts_waiting", "status", "severity", "received_at"))

    id                 = Column(Integer, primary_key=True, index=True)
    location_id        = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False)
    zone_id            = Column(Integer, ForeignKey("cctv_zones.id", ondelete="SET NULL"), nullable=True)
    camera_id          = Column(Integer, ForeignKey("cctv_cameras.id", ondelete="SET NULL"), nullable=True, index=True)
    rule_id            = Column(Integer, ForeignKey("cctv_rules.id", ondelete="SET NULL"), nullable=True)
    source_id          = Column(Integer, ForeignKey("cctv_sources.id", ondelete="SET NULL"), nullable=True)
    event_type         = Column(String(40), nullable=False)
    label              = Column(String(100), nullable=False)
    severity           = Column(String(8), nullable=False)
    confidence         = Column(Float, nullable=True)
    model_name         = Column(String(60), nullable=True)
    model_version      = Column(String(40), nullable=True)
    occurred_at        = Column(DateTime, nullable=False)           # UTC, the first event
    received_at        = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_seen_at       = Column(DateTime, nullable=False)           # UTC, the latest merged event
    repeat_count       = Column(Integer, nullable=False, default=1)
    status             = Column(String(16), nullable=False, default="new")
    assignee_id        = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at    = Column(DateTime, nullable=True)
    acknowledged_by    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    escalation_sent_at = Column(DateTime, nullable=True)             # supervisors told it waits (once)
    legal_hold         = Column(Boolean, nullable=False, default=False)
    clip_url           = Column(String(500), nullable=True)          # the clip in the client's VMS
    closed_at          = Column(DateTime, nullable=True)
    closed_by          = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)


class CctvEvent(Base):
    __tablename__ = "cctv_events"
    __table_args__ = (UniqueConstraint("source_id", "event_id", name="uq_cctv_event"),
                      Index("ix_cctv_events_camera_time", "camera_id", "received_at"))

    id            = Column(Integer, primary_key=True, index=True)
    source_id     = Column(Integer, ForeignKey("cctv_sources.id", ondelete="CASCADE"), nullable=False)
    event_id      = Column(String(100), nullable=False)
    camera_id     = Column(Integer, ForeignKey("cctv_cameras.id", ondelete="SET NULL"), nullable=True)
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=True, index=True)
    alert_id      = Column(Integer, ForeignKey("cctv_alerts.id", ondelete="SET NULL"), nullable=True, index=True)
    outcome       = Column(String(12), nullable=False)
    reason        = Column(String(40), nullable=True)                # not_alerted: no_rule / low_confidence / ...
    event_type    = Column(String(40), nullable=False)
    confidence    = Column(Float, nullable=True)
    model_name    = Column(String(60), nullable=True)
    model_version = Column(String(40), nullable=True)
    occurred_at   = Column(DateTime, nullable=False)
    received_at   = Column(DateTime, nullable=False, default=datetime.utcnow)


class CctvEvidence(Base):
    __tablename__ = "cctv_evidence"

    id          = Column(Integer, primary_key=True, index=True)
    alert_id    = Column(Integer, ForeignKey("cctv_alerts.id", ondelete="CASCADE"), nullable=False, index=True)
    event_ref   = Column(Integer, ForeignKey("cctv_events.id", ondelete="SET NULL"), nullable=True)
    path        = Column(String(300), nullable=False)
    sha256      = Column(String(64), nullable=False)                 # of the picture as received
    size        = Column(Integer, nullable=False)
    captured_at = Column(DateTime, nullable=False)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    purged_at   = Column(DateTime, nullable=True)                    # the file removed by retention (hash kept)


class CctvAction(Base):
    __tablename__ = "cctv_actions"

    id       = Column(Integer, primary_key=True, index=True)
    alert_id = Column(Integer, ForeignKey("cctv_alerts.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    action   = Column(String(16), nullable=False)
    note     = Column(String(500), nullable=True)
    at       = Column(DateTime, nullable=False, default=datetime.utcnow)


class CctvEvidenceAccess(Base):
    __tablename__ = "cctv_evidence_access"

    id          = Column(Integer, primary_key=True, index=True)
    evidence_id = Column(Integer, ForeignKey("cctv_evidence.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id    = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    action      = Column(String(8), nullable=False)                  # view / export
    ip          = Column(String(45), nullable=True)
    at          = Column(DateTime, nullable=False, default=datetime.utcnow)


class CctvStaff(Base):
    __tablename__ = "cctv_staff"
    __table_args__ = (UniqueConstraint("employee_id", "location_id", name="uq_cctv_staff_site"),)

    id          = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True)
    level       = Column(String(10), nullable=False, default="operator")
    granted_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    granted_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
