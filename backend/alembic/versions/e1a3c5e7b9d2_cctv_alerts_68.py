"""Roadmap §68: CCTV alerts for cash-handling and vault areas (sources, zones, cameras, rules, events, alerts,
evidence, actions, evidence access, staff per site, camera outages)

Revision ID: e1a3c5e7b9d2
Revises: d5f7a9c1e3b6
"""
import sqlalchemy as sa
from alembic import op

revision = "e1a3c5e7b9d2"
down_revision = "d5f7a9c1e3b6"
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", sa.Integer, primary_key=True)


def _fk(name, table, ondelete="SET NULL", nullable=True):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade():
    op.create_table(
        "cctv_sources", _id(),
        _fk("entity_id", "legal_entities", "CASCADE", False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("secret_enc", sa.Text, nullable=False),
        sa.Column("approved_versions", sa.JSON, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("last_seen_at", sa.DateTime, nullable=True),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("refused_count", sa.Integer, nullable=False, server_default="0"),
        _fk("created_by", "employees"),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_cctv_sources_id", "cctv_sources", ["id"])
    op.create_index("ix_cctv_sources_entity_id", "cctv_sources", ["entity_id"])

    op.create_table(
        "cctv_zones", _id(),
        _fk("location_id", "locations", "CASCADE", False),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False, server_default="cash_counter"),
        sa.Column("purpose", sa.String(300), nullable=False),
        _fk("owner_id", "employees"),
        sa.Column("retention_days", sa.Integer, nullable=False, server_default="30"),
        sa.Column("hours", sa.JSON, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("location_id", "code", name="uq_cctv_zone_code"),
    )
    op.create_index("ix_cctv_zones_id", "cctv_zones", ["id"])
    op.create_index("ix_cctv_zones_location_id", "cctv_zones", ["location_id"])

    op.create_table(
        "cctv_cameras", _id(),
        _fk("source_id", "cctv_sources", "CASCADE", False),
        sa.Column("source_ref", sa.String(100), nullable=False),
        _fk("zone_id", "cctv_zones", "CASCADE", False),
        _fk("location_id", "locations", "CASCADE", False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("vms_channel", sa.String(100), nullable=True),
        sa.Column("state", sa.String(14), nullable=True),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("last_seen_at", sa.DateTime, nullable=True),
        sa.Column("offline_since", sa.DateTime, nullable=True),
        sa.Column("noisy_since", sa.DateTime, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("source_id", "source_ref", name="uq_cctv_camera_ref"),
    )
    for col in ("id", "source_id", "zone_id", "location_id"):
        op.create_index(f"ix_cctv_cameras_{col}", "cctv_cameras", [col])

    op.create_table(
        "cctv_camera_outages", _id(),
        _fk("camera_id", "cctv_cameras", "CASCADE", False),
        _fk("location_id", "locations", "CASCADE", False),
        sa.Column("started_at", sa.DateTime, nullable=False),
        sa.Column("ended_at", sa.DateTime, nullable=True),
    )
    for col in ("id", "camera_id", "location_id"):
        op.create_index(f"ix_cctv_camera_outages_{col}", "cctv_camera_outages", [col])

    op.create_table(
        "cctv_rules", _id(),
        _fk("zone_id", "cctv_zones", "CASCADE", False),
        _fk("location_id", "locations", "CASCADE", False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("min_confidence", sa.Float, nullable=False, server_default="0.6"),
        sa.Column("severity", sa.String(8), nullable=False, server_default="high"),
        sa.Column("when", sa.String(12), nullable=False, server_default="always"),
        sa.Column("dedupe_minutes", sa.Integer, nullable=False, server_default="10"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("zone_id", "event_type", name="uq_cctv_rule_type"),
    )
    for col in ("id", "zone_id", "location_id"):
        op.create_index(f"ix_cctv_rules_{col}", "cctv_rules", [col])

    op.create_table(
        "cctv_alerts", _id(),
        _fk("location_id", "locations", "CASCADE", False),
        _fk("zone_id", "cctv_zones"),
        _fk("camera_id", "cctv_cameras"),
        _fk("rule_id", "cctv_rules"),
        _fk("source_id", "cctv_sources"),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("confidence", sa.Float, nullable=True),
        sa.Column("model_name", sa.String(60), nullable=True),
        sa.Column("model_version", sa.String(40), nullable=True),
        sa.Column("occurred_at", sa.DateTime, nullable=False),
        sa.Column("received_at", sa.DateTime, nullable=False),
        sa.Column("last_seen_at", sa.DateTime, nullable=False),
        sa.Column("repeat_count", sa.Integer, nullable=False, server_default="1"),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        _fk("assignee_id", "employees"),
        sa.Column("acknowledged_at", sa.DateTime, nullable=True),
        _fk("acknowledged_by", "employees"),
        sa.Column("escalation_sent_at", sa.DateTime, nullable=True),
        sa.Column("legal_hold", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("clip_url", sa.String(500), nullable=True),
        sa.Column("closed_at", sa.DateTime, nullable=True),
        _fk("closed_by", "employees"),
    )
    op.create_index("ix_cctv_alerts_id", "cctv_alerts", ["id"])
    op.create_index("ix_cctv_alerts_camera_id", "cctv_alerts", ["camera_id"])
    op.create_index("ix_cctv_alerts_site_status", "cctv_alerts", ["location_id", "status", "occurred_at"])
    op.create_index("ix_cctv_alerts_waiting", "cctv_alerts", ["status", "severity", "received_at"])

    op.create_table(
        "cctv_events", _id(),
        _fk("source_id", "cctv_sources", "CASCADE", False),
        sa.Column("event_id", sa.String(100), nullable=False),
        _fk("camera_id", "cctv_cameras"),
        _fk("location_id", "locations", "CASCADE"),
        _fk("alert_id", "cctv_alerts"),
        sa.Column("outcome", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(40), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("confidence", sa.Float, nullable=True),
        sa.Column("model_name", sa.String(60), nullable=True),
        sa.Column("model_version", sa.String(40), nullable=True),
        sa.Column("occurred_at", sa.DateTime, nullable=False),
        sa.Column("received_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("source_id", "event_id", name="uq_cctv_event"),
    )
    op.create_index("ix_cctv_events_id", "cctv_events", ["id"])
    op.create_index("ix_cctv_events_location_id", "cctv_events", ["location_id"])
    op.create_index("ix_cctv_events_alert_id", "cctv_events", ["alert_id"])
    op.create_index("ix_cctv_events_camera_time", "cctv_events", ["camera_id", "received_at"])

    op.create_table(
        "cctv_evidence", _id(),
        _fk("alert_id", "cctv_alerts", "CASCADE", False),
        _fk("event_ref", "cctv_events"),
        sa.Column("path", sa.String(300), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("captured_at", sa.DateTime, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("purged_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_cctv_evidence_id", "cctv_evidence", ["id"])
    op.create_index("ix_cctv_evidence_alert_id", "cctv_evidence", ["alert_id"])

    op.create_table(
        "cctv_actions", _id(),
        _fk("alert_id", "cctv_alerts", "CASCADE", False),
        _fk("actor_id", "employees"),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_cctv_actions_id", "cctv_actions", ["id"])
    op.create_index("ix_cctv_actions_alert_id", "cctv_actions", ["alert_id"])

    op.create_table(
        "cctv_evidence_access", _id(),
        _fk("evidence_id", "cctv_evidence", "CASCADE", False),
        _fk("actor_id", "employees"),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_cctv_evidence_access_id", "cctv_evidence_access", ["id"])
    op.create_index("ix_cctv_evidence_access_evidence_id", "cctv_evidence_access", ["evidence_id"])

    op.create_table(
        "cctv_staff", _id(),
        _fk("employee_id", "employees", "CASCADE", False),
        _fk("location_id", "locations", "CASCADE", False),
        sa.Column("level", sa.String(10), nullable=False, server_default="operator"),
        _fk("granted_by", "employees"),
        sa.Column("granted_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("employee_id", "location_id", name="uq_cctv_staff_site"),
    )
    for col in ("id", "employee_id", "location_id"):
        op.create_index(f"ix_cctv_staff_{col}", "cctv_staff", [col])


def downgrade():
    for table in ("cctv_staff", "cctv_evidence_access", "cctv_actions", "cctv_evidence", "cctv_events",
                  "cctv_alerts", "cctv_rules", "cctv_camera_outages", "cctv_cameras", "cctv_zones", "cctv_sources"):
        op.drop_table(table)
