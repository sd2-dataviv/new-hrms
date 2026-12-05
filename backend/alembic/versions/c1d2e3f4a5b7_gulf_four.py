"""Phase 6 D: Qatar, Kuwait, Oman and Bahrain get their own payroll packs.

Entities in those countries had the placeholder pack "gulf" (no rules); now
each has its country's pack. Their saved rule overrides are kept.

Revision ID: c1d2e3f4a5b7
Revises: b0c1d2e3f4a6
"""
from alembic import op

revision = "c1d2e3f4a5b7"
down_revision = "b0c1d2e3f4a6"
branch_labels = None
depends_on = None

PACKS = {"QA": "qatar", "KW": "kuwait", "OM": "oman", "BH": "bahrain"}


def upgrade() -> None:
    for country, pack in PACKS.items():
        op.execute(f"UPDATE legal_entities SET payroll_pack = '{pack}' WHERE country = '{country}'")


def downgrade() -> None:
    for country in PACKS:
        op.execute(f"UPDATE legal_entities SET payroll_pack = 'gulf' WHERE country = '{country}'")
