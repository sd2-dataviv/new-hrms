"""§66 phase 3: offboarding playbooks (redundancy, confidential exits, next of kin, exit meeting, alerts,
the settlement's payee, exit steps per kind)
(2026-12-25)

Revision ID: f3a5c7e9b1d4
Revises: e1a3c5e7b9d2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f3a5c7e9b1d4'
down_revision: Union[str, None] = 'e1a3c5e7b9d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (title, owner, offset days, required, help, exit kinds): as app.services.exits.EXIT_STEPS_69
_STEPS = [
    ("Security: switch off the badge, gate and building access", "security", 0, True,
     "Before the person is told, for a confidential exit.", ["termination", "not_confirmed", "redundancy", "absconding"]),
    ("Notice to the labour office", "hr", -7, True,
     "Where the law asks for it (India: retrenchment notice to the government).", ["redundancy"]),
    ("Redundancy letter handed over", "hr", -7, True, "Notice pay and redundancy pay are in the F&F.", ["redundancy"]),
    ("Contact the next of kin", "hr", 0, True, "Their details are on the exit page.", ["death"]),
    ("Welfare and funeral support request", "hr", 0, False, "The company's welfare or funeral help, if any.", ["death"]),
    ("Documents and payments to the next of kin", "hr", 0, True, "The F&F is paid to the next of kin.", ["death"]),
    ("Documents posted to the last known address", "hr", 0, True,
     "Record the date and address on the exit page (Documents Posted).", ["absconding"]),
    ("Pension and insurer exit notice", "hr", -7, False, "Tell the pension fund and the insurer.", ["retirement"]),
]
_PERSONAL = ("Handover done", "Exit interview offered")      # skipped when the person cannot do them
_ALL_BUT = ["resignation", "termination", "end_of_contract", "retirement", "not_confirmed", "other", "redundancy"]


def upgrade() -> None:
    op.add_column('exit_cases', sa.Column('confidential', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('exit_cases', sa.Column('released_at', sa.DateTime(), nullable=True))
    op.add_column('exit_cases', sa.Column('released_by', sa.Integer(),
                                          sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True))
    op.add_column('exit_cases', sa.Column('next_of_kin', sa.JSON(), nullable=True))
    op.add_column('exit_cases', sa.Column('notice_pay_days', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('exit_cases', sa.Column('meeting', sa.JSON(), nullable=True))
    op.add_column('final_settlements', sa.Column('payee', sa.JSON(), nullable=True))
    op.create_table(
        'exit_alerts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(12), nullable=False),
        sa.Column('on_date', sa.Date(), nullable=False),
        sa.Column('days', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(10), nullable=False, server_default='open'),
        sa.Column('close_reason', sa.String(300), nullable=True),
        sa.Column('exit_id', sa.Integer(), sa.ForeignKey('exit_cases.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.Column('closed_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
    )
    op.create_index('ix_exit_alerts_id', 'exit_alerts', ['id'])
    op.create_index('ix_exit_alerts_employee_id', 'exit_alerts', ['employee_id'])
    op.create_index('ix_exit_alerts_status', 'exit_alerts', ['status'])
    op.create_index('uq_exit_alert_open', 'exit_alerts', ['employee_id', 'kind'], unique=True,
                    postgresql_where=sa.text("status = 'open'"), sqlite_where=sa.text("status = 'open'"))
    # the new steps on each existing exit template (new templates get them from EXIT_STEPS_69)
    conn = op.get_bind()
    steps = sa.table('journey_steps', sa.column('id', sa.Integer), sa.column('template_id', sa.Integer),
                     sa.column('sort', sa.Integer), sa.column('title', sa.String), sa.column('owner', sa.String),
                     sa.column('offset_days', sa.Integer), sa.column('required', sa.Boolean),
                     sa.column('type', sa.String), sa.column('help', sa.String), sa.column('config', sa.JSON))
    for (tid,) in conn.execute(sa.text("SELECT id FROM journey_templates WHERE kind = 'exit'")).fetchall():
        top = conn.execute(sa.text("SELECT COALESCE(MAX(sort), 0) FROM journey_steps WHERE template_id = :t"),
                           {"t": tid}).scalar() or 0
        have = {r[0] for r in conn.execute(sa.text("SELECT title FROM journey_steps WHERE template_id = :t"),
                                           {"t": tid})}
        for i, (title, owner, offset, required, help_, kinds) in enumerate(_STEPS):
            if title not in have:
                conn.execute(steps.insert().values(template_id=tid, sort=top + (i + 1) * 10, title=title, owner=owner,
                                                   offset_days=offset, required=required, type="checklist",
                                                   help=help_, config={"exit_kinds": kinds}))
        for sid, title in conn.execute(sa.text("SELECT id, title FROM journey_steps WHERE template_id = :t"),
                                       {"t": tid}).fetchall():
            if any(title.startswith(p) for p in _PERSONAL):
                conn.execute(steps.update().where(steps.c.id == sid).values(config={"exit_kinds": _ALL_BUT}))


def downgrade() -> None:
    titles = ", ".join("'" + t[0].replace("'", "''") + "'" for t in _STEPS)
    op.execute(f"DELETE FROM journey_steps WHERE title IN ({titles}) "
               "AND template_id IN (SELECT id FROM journey_templates WHERE kind = 'exit')")
    op.drop_index('uq_exit_alert_open', table_name='exit_alerts')
    op.drop_index('ix_exit_alerts_status', table_name='exit_alerts')
    op.drop_index('ix_exit_alerts_employee_id', table_name='exit_alerts')
    op.drop_index('ix_exit_alerts_id', table_name='exit_alerts')
    op.drop_table('exit_alerts')
    op.drop_column('final_settlements', 'payee')
    for c in ('meeting', 'notice_pay_days', 'next_of_kin', 'released_by', 'released_at', 'confidential'):
        op.drop_column('exit_cases', c)
