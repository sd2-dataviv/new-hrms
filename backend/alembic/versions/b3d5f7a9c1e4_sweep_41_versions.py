"""Roadmap 41: version columns (two-tab saves), one open profile request / exit / internship,
the import batch's company, piece rates kept on production entries, hr_policies.is_active not null
(2026-12-09)

Revision ID: b3d5f7a9c1e4
Revises: a5c9e3f7b1d2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b3d5f7a9c1e4'
down_revision: Union[str, None] = 'a5c9e3f7b1d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

VERSIONED = ("departments", "locations", "legal_entities", "divisions", "custom_fields", "shifts",
             "benefit_plans", "agencies")
UNIQUE = (
    ("uq_profile_change_open", "profile_change_requests", ("employee_id", "group"), "status = 'pending'"),
    ("uq_exit_open", "exit_cases", ("employee_id",), "status IN ('requested', 'acknowledged', 'approved')"),
    ("uq_internship_current", "internships", ("employee_id",), "status IN ('planned', 'active')"),
)
RATES = ("rate", "target_per_day", "incentive_rate")


def upgrade() -> None:
    bind = op.get_bind()
    for t in VERSIONED:
        op.add_column(t, sa.Column('updated_at', sa.DateTime(), nullable=False,
                                   server_default=sa.text("(now() at time zone 'utc')")))

    for name, table, cols, where in UNIQUE:
        keys = ", ".join(f'"{c}"' for c in cols)
        dupes = bind.execute(sa.text(f"SELECT count(*) FROM (SELECT {keys} FROM {table} WHERE {where} "
                                     f"GROUP BY {keys} HAVING count(*) > 1) d")).scalar() or 0
        if dupes:                                   # existing data is never changed here
            print(f"NOTE: index {name} not created: {dupes} employee(s) have more than one open row in {table}")
            continue
        op.create_index(name, table, list(cols), unique=True, postgresql_where=sa.text(where))

    op.add_column('import_batches', sa.Column('entity_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_import_batches_entity', 'import_batches', 'legal_entities', ['entity_id'], ['id'],
                          ondelete='SET NULL')
    op.create_index('ix_import_batches_entity_id', 'import_batches', ['entity_id'])

    for c in RATES:
        op.add_column('production_entries', sa.Column(c, sa.Float(), nullable=True))
    op.execute("UPDATE production_entries pe SET rate = pr.rate, target_per_day = pr.target_per_day, "
               "incentive_rate = pr.incentive_rate FROM piece_rates pr WHERE pr.id = pe.piece_rate_id")

    op.execute("UPDATE hr_policies SET is_active = true WHERE is_active IS NULL")
    op.alter_column('hr_policies', 'is_active', existing_type=sa.Boolean(), nullable=False,
                    server_default=sa.true())


def downgrade() -> None:
    op.alter_column('hr_policies', 'is_active', existing_type=sa.Boolean(), nullable=True, server_default=None)
    for c in reversed(RATES):
        op.drop_column('production_entries', c)
    op.drop_index('ix_import_batches_entity_id', table_name='import_batches')
    op.drop_constraint('fk_import_batches_entity', 'import_batches', type_='foreignkey')
    op.drop_column('import_batches', 'entity_id')
    for name, *_ in reversed(UNIQUE):
        op.execute(f"DROP INDEX IF EXISTS {name}")
    for t in reversed(VERSIONED):
        op.drop_column(t, 'updated_at')
