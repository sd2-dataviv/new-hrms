"""Roadmap 28 N: instant reimbursements: claims paid at once and travel advances paid through payment batches
(2026-11-28)

Revision ID: bb63ac1d8988
Revises: 61a858652c4d
"""
import sqlalchemy as sa
from alembic import op

revision = "bb63ac1d8988"
down_revision = "61a858652c4d"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("expense_claims") as b:
        b.add_column(sa.Column("pay_now", sa.Boolean, nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("pay_now_asked", sa.Boolean, nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("paid_via", sa.String(10), nullable=True))
        b.add_column(sa.Column("payment_ref", sa.String(40), nullable=True))
    op.execute("UPDATE expense_claims SET paid_via = 'payroll' WHERE status = 'paid' AND payroll_year IS NOT NULL")
    with op.batch_alter_table("travel_requests") as b:
        b.add_column(sa.Column("advance_payment_ref", sa.String(40), nullable=True))
    with op.batch_alter_table("payout_lines") as b:
        b.add_column(sa.Column("claim_id", sa.Integer, sa.ForeignKey("expense_claims.id", ondelete="SET NULL",
                                                                     name="fk_payout_lines_claim_id"), nullable=True))
        b.add_column(sa.Column("trip_id", sa.Integer, sa.ForeignKey("travel_requests.id", ondelete="SET NULL",
                                                                    name="fk_payout_lines_trip_id"), nullable=True))
    op.create_index("ix_payout_lines_claim_id", "payout_lines", ["claim_id"])


def downgrade():
    op.drop_index("ix_payout_lines_claim_id", table_name="payout_lines")
    with op.batch_alter_table("payout_lines") as b:
        b.drop_column("trip_id")
        b.drop_column("claim_id")
    with op.batch_alter_table("travel_requests") as b:
        b.drop_column("advance_payment_ref")
    with op.batch_alter_table("expense_claims") as b:
        b.drop_column("payment_ref")
        b.drop_column("paid_via")
        b.drop_column("pay_now_asked")
        b.drop_column("pay_now")
