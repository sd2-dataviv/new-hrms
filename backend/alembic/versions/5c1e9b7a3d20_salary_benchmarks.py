"""Roadmap 28 Q: salary benchmarking: market sources, rates, maps (2026-11-28)

Revision ID: 5c1e9b7a3d20
Revises: 28ffdcc0f2fc
"""
import sqlalchemy as sa
from alembic import op

revision = "5c1e9b7a3d20"
down_revision = "28ffdcc0f2fc"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "market_sources",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("as_of", sa.Date, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("basis", sa.String(10), nullable=False, server_default="monthly"),
        sa.Column("ageing_pct", sa.Float, nullable=True),
        sa.Column("file_name", sa.String(200), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("uploaded_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_market_sources_id", "market_sources", ["id"])
    op.create_table(
        "market_rates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source_id", sa.Integer, sa.ForeignKey("market_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_key", sa.String(160), nullable=False),
        sa.Column("job_code", sa.String(60), nullable=True),
        sa.Column("job_title", sa.String(150), nullable=True),
        sa.Column("level", sa.String(60), nullable=True),
        sa.Column("region", sa.String(80), nullable=True),
        sa.Column("p10", sa.Float, nullable=True),
        sa.Column("p25", sa.Float, nullable=True),
        sa.Column("p50", sa.Float, nullable=False),
        sa.Column("p75", sa.Float, nullable=True),
        sa.Column("p90", sa.Float, nullable=True),
    )
    op.create_index("ix_market_rates_id", "market_rates", ["id"])
    op.create_index("ix_market_rates_source_id", "market_rates", ["source_id"])
    op.create_index("ix_market_rates_job_key", "market_rates", ["job_key"])
    op.create_table(
        "market_maps",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("job_key", sa.String(160), nullable=False),
        sa.Column("designation", sa.String(100), nullable=False),
        sa.Column("grade_id", sa.Integer, sa.ForeignKey("pay_grades.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_market_maps_id", "market_maps", ["id"])
    op.create_index("ix_market_maps_job_key", "market_maps", ["job_key"])
    op.create_table(
        "market_region_maps",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("region", sa.String(80), nullable=False),
        sa.Column("location_ids", sa.JSON, nullable=False),
    )
    op.create_index("ix_market_region_maps_id", "market_region_maps", ["id"])


def downgrade():
    op.drop_table("market_region_maps")
    op.drop_table("market_maps")
    op.drop_table("market_rates")
    op.drop_table("market_sources")
