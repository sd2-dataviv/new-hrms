"""Phase 14 C: assets register (asset_categories with the default set, assets, asset_movements)

Revision ID: d7f9b1c3e5a6
Revises: c5e7a9b1d3f4
"""
import sqlalchemy as sa
from alembic import op

revision = "d7f9b1c3e5a6"
down_revision = "c5e7a9b1d3f4"
branch_labels = None
depends_on = None

DEFAULTS = [  # name, prefix, life years, sort
    ("Laptop", "LAP", 3, 1), ("Desktop", "DSK", 4, 2), ("Phone", "PHN", 2, 3), ("SIM card", "SIM", 0, 4),
    ("Tablet", "TAB", 3, 5), ("Tool / equipment", "TOL", 5, 6), ("Vehicle", "VEH", 8, 7),
    ("Uniform set", "UNI", 1, 8), ("Access card", "ACC", 0, 9), ("Other", "OTH", 3, 10),
]


def upgrade() -> None:
    cats = op.create_table(
        "asset_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
        sa.Column("prefix", sa.String(8), nullable=False),
        sa.Column("life_years", sa.Float(), nullable=False, server_default="3"),
        sa.Column("owners", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.bulk_insert(cats, [{"name": n, "prefix": p, "life_years": y, "owners": [], "sort": s, "is_active": True}
                          for n, p, y, s in DEFAULTS])
    op.create_table(
        "assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tag", sa.String(30), nullable=False, unique=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("asset_categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("serial", sa.String(80), nullable=True),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("cost", sa.Float(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("supplier", sa.String(120), nullable=True),
        sa.Column("invoice_no", sa.String(60), nullable=True),
        sa.Column("warranty_end", sa.Date(), nullable=True),
        sa.Column("amc_end", sa.Date(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="in_stock"),
        sa.Column("condition", sa.String(10), nullable=False, server_default="good"),
        sa.Column("holder_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_at", sa.DateTime(), nullable=True),
        sa.Column("expected_return", sa.Date(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("exit_charge", sa.Float(), nullable=True),
        sa.Column("exit_charge_note", sa.String(200), nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("category_id", "serial", name="uq_asset_serial"),
    )
    for col in ("category_id", "location_id", "status", "holder_id"):
        op.create_index(f"ix_assets_{col}", "assets", [col])
    op.create_table(
        "asset_movements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("person_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("by_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("condition", sa.String(10), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("cost", sa.Float(), nullable=True),
        sa.Column("vendor", sa.String(120), nullable=True),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_asset_movements_asset_id", "asset_movements", ["asset_id"])


def downgrade() -> None:
    op.drop_table("asset_movements")
    op.drop_table("assets")
    op.drop_table("asset_categories")
