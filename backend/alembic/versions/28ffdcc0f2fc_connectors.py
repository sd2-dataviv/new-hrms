"""Roadmap 28 P: ready-made connectors: accounting apps (Zoho Books, QuickBooks, Tally), calendar feeds,
Slack / Teams channels, the year so far from the old payroll (2026-11-28)

Revision ID: 28ffdcc0f2fc
Revises: bb63ac1d8988
"""
import sqlalchemy as sa
from alembic import op

revision = "28ffdcc0f2fc"
down_revision = "bb63ac1d8988"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "calendar_feeds",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("token_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("last_used_at", sa.DateTime, nullable=True),
        sa.Column("revoked_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_calendar_feeds_employee_id", "calendar_feeds", ["employee_id"])
    op.create_table(
        "chat_channels",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("url_sealed", sa.Text, nullable=False),
        sa.Column("events", sa.JSON, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("failures", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_status", sa.String(40), nullable=True),
        sa.Column("last_sent_at", sa.DateTime, nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )


    op.create_table(
        "ytd_figures",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        *[sa.Column(c, sa.Float, nullable=False, server_default="0") for c in
          ("gross", "basic", "hra", "pf", "esi", "pt", "tds")],
        sa.Column("source", sa.String(120), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("employee_id", "year", "month", name="uq_ytd_figure"),
    )
    op.create_index("ix_ytd_figures_employee_id", "ytd_figures", ["employee_id"])
    op.create_table(
        "connectors",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("name", sa.String(100), nullable=True),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("settings", sa.JSON, nullable=False),
        sa.Column("client_id", sa.String(200), nullable=True),
        sa.Column("client_secret_sealed", sa.Text, nullable=True),
        sa.Column("refresh_token_sealed", sa.Text, nullable=True),
        sa.Column("access_token_sealed", sa.Text, nullable=True),
        sa.Column("access_expires_at", sa.DateTime, nullable=True),
        sa.Column("refresh_expires_at", sa.DateTime, nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("last_sync_at", sa.DateTime, nullable=True),
        sa.Column("last_error", sa.String(500), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "ledger_maps",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("connector_id", sa.Integer, sa.ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ledger_key", sa.String(30), nullable=False),
        sa.Column("account_id", sa.String(60), nullable=False),
        sa.Column("account_name", sa.String(150), nullable=True),
    )
    op.create_index("ix_ledger_maps_connector_id", "ledger_maps", ["connector_id"])
    op.create_table(
        "connector_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("connector_id", sa.Integer, sa.ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="error"),
        sa.Column("digest", sa.String(64), nullable=True),
        sa.Column("their_ref", sa.String(80), nullable=True),
        sa.Column("their_token", sa.String(20), nullable=True),
        sa.Column("totals", sa.JSON, nullable=True),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_connector_runs_connector_id", "connector_runs", ["connector_id"])


def downgrade():
    op.drop_index("ix_connector_runs_connector_id", table_name="connector_runs")
    op.drop_table("connector_runs")
    op.drop_index("ix_ledger_maps_connector_id", table_name="ledger_maps")
    op.drop_table("ledger_maps")
    op.drop_table("connectors")
    op.drop_index("ix_ytd_figures_employee_id", table_name="ytd_figures")
    op.drop_table("ytd_figures")
    op.drop_table("chat_channels")
    op.drop_index("ix_calendar_feeds_employee_id", table_name="calendar_feeds")
    op.drop_table("calendar_feeds")
