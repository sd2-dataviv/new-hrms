"""Real data round fixes: overtime minimum / rounding per shift, factory premises per site (2026-12-01)

Revision ID: c6e3a9d2b4f1
Revises: b5d2e8f1a7c3
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "c6e3a9d2b4f1"
down_revision = "b5d2e8f1a7c3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("shifts", sa.Column("ot_min_minutes", sa.Integer, nullable=False, server_default="0"))
    op.add_column("shifts", sa.Column("ot_round_minutes", sa.Integer, nullable=False, server_default="0"))
    op.add_column("locations", sa.Column("is_factory", sa.Boolean, nullable=False, server_default=sa.false()))
    # Sites of an entity with factory rules on stay factories until HR unticks an office
    conn = op.get_bind()
    factory_ids = []
    for eid, rules in conn.execute(sa.text("SELECT id, rules FROM legal_entities")):
        r = json.loads(rules) if isinstance(rules, str) else (rules or {})
        if r.get("factory"):
            factory_ids.append(eid)
    if factory_ids:
        conn.execute(sa.text("UPDATE locations SET is_factory = true WHERE entity_id IN :ids")
                     .bindparams(sa.bindparam("ids", expanding=True)), {"ids": factory_ids})


def downgrade():
    op.drop_column("locations", "is_factory")
    op.drop_column("shifts", "ot_round_minutes")
    op.drop_column("shifts", "ot_min_minutes")
