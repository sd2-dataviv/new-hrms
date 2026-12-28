"""§66 phase 11 (§77): SOP leftovers: the resignation letter, an earlier probation reminder, document review dates,
JD template versions and proposals, internal applicants, a face threshold per camera, privacy requests; new default
exit steps; a failed knock-out answer goes to HR review on a new install (2026-12-26)

Revision ID: 1a9a4798ecac
Revises: 752eb7d96f80
"""
import json
from datetime import datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '1a9a4798ecac'
down_revision: Union[str, None] = '752eb7d96f80'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (title, owner, offset days, required, help, exit kinds or None for every kind): as app.services.exits.EXIT_STEPS_77
_STEPS = [
    ("Transfer or close the company phone number", "it", 0, False,
     "Move the number to the person or close it, and check the SIM is back.", None),
    ("Fixed-asset transfer notice to Finance", "finance", 0, False,
     "Tell Finance which company assets the person held and who holds them now.", None),
    ("Share counselling and support information", "hr", -7, False,
     "Outplacement, counselling and how the redundancy pay is worked out.", ["redundancy"]),
]
_PENSION = "Pension and insurer exit notice"
_PENSION_KINDS = ["retirement", "resignation", "termination", "redundancy", "end_of_contract"]
_steps = sa.table('journey_steps', sa.column('id', sa.Integer), sa.column('template_id', sa.Integer),
                  sa.column('sort', sa.Integer), sa.column('title', sa.String), sa.column('owner', sa.String),
                  sa.column('offset_days', sa.Integer), sa.column('type', sa.String),
                  sa.column('required', sa.Boolean), sa.column('help', sa.String), sa.column('config', sa.JSON))


def _cfg(config) -> dict:
    cfg = json.loads(config) if isinstance(config, str) else config
    return cfg if isinstance(cfg, dict) else {}


def _id():
    return sa.Column("id", sa.Integer, primary_key=True)


def _fk(name, table, ondelete=None, nullable=True):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def _ix(table, *cols):
    for c in cols:
        op.create_index(f"ix_{table}_{c}", table, [c])


def _exit_steps(conn) -> None:
    """The new steps on each existing exit template (new templates get them from EXIT_STEPS_77); the pension and
    insurer notice for more kinds where HR has not changed its kinds."""
    for (tid,) in conn.execute(sa.text("SELECT id FROM journey_templates WHERE kind = 'exit'")).fetchall():
        top = conn.execute(sa.text("SELECT COALESCE(MAX(sort), 0) FROM journey_steps WHERE template_id = :t"),
                           {"t": tid}).scalar() or 0
        have = {r[0] for r in conn.execute(sa.text("SELECT title FROM journey_steps WHERE template_id = :t"),
                                           {"t": tid}).fetchall()}
        for i, (title, owner, offset, required, help_, kinds) in enumerate(_STEPS):
            if title not in have:
                conn.execute(_steps.insert().values(template_id=tid, sort=top + (i + 1) * 10, title=title, owner=owner,
                                                    offset_days=offset, type="checklist", required=required,
                                                    help=help_, config={"exit_kinds": kinds} if kinds else {}))
        for sid, config in conn.execute(sa.text("SELECT id, config FROM journey_steps WHERE template_id = :t "
                                                "AND title = :n"), {"t": tid, "n": _PENSION}).fetchall():
            cfg = _cfg(config)
            if cfg.get("exit_kinds") == ["retirement"]:
                conn.execute(_steps.update().where(_steps.c.id == sid).values(config={**cfg, "exit_kinds": _PENSION_KINDS}))


def _pin_knockout(conn) -> None:
    """New default: a failed knock-out answer goes to HR review. An install that already hires keeps today's automatic
    rejection unless HR saved a choice: the old default is written into its setting."""
    row = conn.execute(sa.text("SELECT value FROM app_settings WHERE key = 'recruit'")).first()
    try:
        saved = json.loads(row[0]) if row and row[0] else {}
    except ValueError:
        return
    if not isinstance(saved, dict) or "meera_knockout" in saved:
        return
    hires = conn.execute(sa.text("SELECT 1 FROM vacancies LIMIT 1")).first() is not None
    if row is None and not hires:
        return
    saved["meera_knockout"] = True
    if row is None:
        conn.execute(sa.text("INSERT INTO app_settings (key, value, updated_at) VALUES ('recruit', :v, :t)"),
                     {"v": json.dumps(saved), "t": datetime.utcnow()})
    else:
        conn.execute(sa.text("UPDATE app_settings SET value = :v WHERE key = 'recruit'"), {"v": json.dumps(saved)})


def upgrade() -> None:
    op.add_column('exit_cases', sa.Column('resignation_file', sa.JSON(), nullable=True))
    op.add_column('probation_policies', sa.Column('early_reminder_days', sa.Integer(), nullable=False,
                                                  server_default='0'))
    op.add_column('employee_id_documents', sa.Column('review_date', sa.Date(), nullable=True))
    _ix('employee_id_documents', 'review_date')
    op.add_column('job_templates', sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('job_templates', sa.Column('file', sa.JSON(), nullable=True))
    op.add_column('applicants', _fk('internal_employee_id', 'employees', 'SET NULL'))
    _ix('applicants', 'internal_employee_id')
    op.add_column('cameras', sa.Column('min_score', sa.Float(), nullable=True))

    op.create_table(
        'job_template_versions', _id(),
        _fk('template_id', 'job_templates', 'CASCADE', nullable=False),
        sa.Column('version', sa.Integer, nullable=False),
        sa.Column('fields', sa.JSON, nullable=False),
        sa.Column('file', sa.JSON, nullable=True),
        sa.Column('note', sa.String(300), nullable=True),
        _fk('changed_by', 'employees', 'SET NULL'),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.UniqueConstraint('template_id', 'version', name='uq_job_template_version'),
    )
    _ix('job_template_versions', 'id', 'template_id')

    op.create_table(
        'job_template_proposals', _id(),
        _fk('template_id', 'job_templates', 'CASCADE', nullable=False),
        sa.Column('base_version', sa.Integer, nullable=False),
        sa.Column('changes', sa.JSON, nullable=False),
        sa.Column('note', sa.String(500), nullable=True),
        sa.Column('status', sa.String(10), nullable=False, server_default='pending'),
        _fk('proposed_by', 'employees', 'SET NULL'),
        _fk('decided_by', 'employees', 'SET NULL'),
        sa.Column('decided_at', sa.DateTime, nullable=True),
        sa.Column('decision_note', sa.String(500), nullable=True),
        sa.Column('version_made', sa.Integer, nullable=True),
        sa.Column('created_at', sa.DateTime, nullable=False),
    )
    _ix('job_template_proposals', 'id', 'template_id', 'status', 'proposed_by')

    op.create_table(
        'privacy_requests', _id(),
        sa.Column('kind', sa.String(12), nullable=False),
        _fk('employee_id', 'employees', 'SET NULL'),
        sa.Column('requester_name', sa.String(120), nullable=False),
        sa.Column('requester_contact', sa.String(150), nullable=True),
        sa.Column('details', sa.Text, nullable=False),
        sa.Column('channel', sa.String(10), nullable=False, server_default='app'),
        sa.Column('received_at', sa.DateTime, nullable=False),
        sa.Column('due_on', sa.Date, nullable=False),
        sa.Column('extended_to', sa.Date, nullable=True),
        sa.Column('extension_reason', sa.String(300), nullable=True),
        sa.Column('status', sa.String(12), nullable=False, server_default='open'),
        _fk('owner_id', 'employees', 'SET NULL'),
        sa.Column('outcome', sa.Text, nullable=True),
        sa.Column('history', sa.JSON, nullable=False),
        sa.Column('closed_at', sa.DateTime, nullable=True),
        _fk('closed_by', 'employees', 'SET NULL'),
        _fk('created_by', 'employees', 'SET NULL'),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('updated_at', sa.DateTime, nullable=False),
    )
    _ix('privacy_requests', 'id', 'employee_id', 'due_on', 'status')

    conn = op.get_bind()
    _exit_steps(conn)
    _pin_knockout(conn)


def downgrade() -> None:
    conn = op.get_bind()
    # the old default was automatic rejection, so a pinned "true" changes nothing there
    row = conn.execute(sa.text("SELECT value FROM app_settings WHERE key = 'recruit'")).first()
    try:
        saved = json.loads(row[0]) if row and row[0] else None
    except ValueError:
        saved = None
    if isinstance(saved, dict) and saved.get("meera_knockout") is True:
        saved.pop("meera_knockout")
        conn.execute(sa.text("UPDATE app_settings SET value = :v WHERE key = 'recruit'"), {"v": json.dumps(saved)})
    for sid, config in conn.execute(sa.text("SELECT s.id, s.config FROM journey_steps s JOIN journey_templates t "
                                            "ON t.id = s.template_id WHERE t.kind = 'exit' AND s.title = :n"),
                                    {"n": _PENSION}).fetchall():
        cfg = _cfg(config)
        if cfg.get("exit_kinds") == _PENSION_KINDS:
            conn.execute(_steps.update().where(_steps.c.id == sid).values(config={**cfg, "exit_kinds": ["retirement"]}))
    titles = ", ".join("'" + t[0].replace("'", "''") + "'" for t in _STEPS)
    op.execute(f"DELETE FROM journey_steps WHERE title IN ({titles}) "
               "AND template_id IN (SELECT id FROM journey_templates WHERE kind = 'exit')")

    op.drop_table('privacy_requests')
    op.drop_table('job_template_proposals')
    op.drop_table('job_template_versions')
    op.drop_column('cameras', 'min_score')
    op.drop_index('ix_applicants_internal_employee_id', table_name='applicants')
    op.drop_column('applicants', 'internal_employee_id')
    op.drop_column('job_templates', 'file')
    op.drop_column('job_templates', 'version')
    op.drop_index('ix_employee_id_documents_review_date', table_name='employee_id_documents')
    op.drop_column('employee_id_documents', 'review_date')
    op.drop_column('probation_policies', 'early_reminder_days')
    op.drop_column('exit_cases', 'resignation_file')
