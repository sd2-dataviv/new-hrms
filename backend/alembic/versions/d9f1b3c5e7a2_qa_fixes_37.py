"""Roadmap 37: QA report fixes (leave cancel and ledger, exit reportees' new manager, two exit steps,
review cycles' minimum tenure)
(2026-12-08)

Revision ID: d9f1b3c5e7a2
Revises: c2e8a4f6b0d1
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd9f1b3c5e7a2'
down_revision: Union[str, None] = 'c2e8a4f6b0d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_STEPS = [
    ("Reassign direct reports", True,
     "At the end of the last day any reportees left move to the manager chosen at approval "
     "(default: this person's own manager)."),
    ("Close open leave requests", False, "Leave after the last day is cancelled automatically when access ends."),
]


def upgrade() -> None:
    op.add_column('leave_requests', sa.Column('ledger', sa.JSON(), nullable=True))
    op.add_column('leave_requests', sa.Column('cancelled_by', sa.Integer(),
                                              sa.ForeignKey('employees.id'), nullable=True))
    op.add_column('leave_requests', sa.Column('cancelled_at', sa.DateTime(), nullable=True))
    op.add_column('leave_requests', sa.Column('cancel_note', sa.String(500), nullable=True))
    op.add_column('exit_cases', sa.Column('reports_to_id', sa.Integer(),
                                          sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True))
    op.add_column('review_cycles', sa.Column('min_tenure_days', sa.Integer(), nullable=False, server_default='90'))
    # the two new clearance steps on each existing exit template (new ones get them from EXIT_STEPS)
    conn = op.get_bind()
    steps = sa.table('journey_steps', sa.column('template_id', sa.Integer), sa.column('sort', sa.Integer),
                     sa.column('title', sa.String), sa.column('owner', sa.String),
                     sa.column('offset_days', sa.Integer), sa.column('required', sa.Boolean),
                     sa.column('type', sa.String), sa.column('help', sa.String), sa.column('config', sa.JSON))
    for (tid,) in conn.execute(sa.text("SELECT id FROM journey_templates WHERE kind = 'exit'")).fetchall():
        top = conn.execute(sa.text("SELECT COALESCE(MAX(sort), 0) FROM journey_steps WHERE template_id = :t"),
                           {"t": tid}).scalar() or 0
        have = {r[0] for r in conn.execute(sa.text("SELECT title FROM journey_steps WHERE template_id = :t"),
                                           {"t": tid})}
        for i, (title, required, help_) in enumerate(_STEPS):
            if title not in have:
                conn.execute(steps.insert().values(template_id=tid, sort=top + (i + 1) * 10, title=title, owner="hr",
                                                   offset_days=-1, required=required, type="checklist", help=help_,
                                                   config={}))


def downgrade() -> None:
    op.execute("DELETE FROM journey_steps WHERE title IN ('Reassign direct reports', 'Close open leave requests') "
               "AND template_id IN (SELECT id FROM journey_templates WHERE kind = 'exit')")
    op.drop_column('review_cycles', 'min_tenure_days')
    op.drop_column('exit_cases', 'reports_to_id')
    for c in ('cancel_note', 'cancelled_at', 'cancelled_by', 'ledger'):
        op.drop_column('leave_requests', c)
