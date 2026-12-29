"""§80 (Phase 14): the SOP details. Named posting channels, the selection call, grade levels, yearly disclosures,
the redundancy meetings and the absence confirmations; data: the SOP's exit steps on existing exit templates and the
parking pass / workspace asset categories where a company has categories. Additive; downgrade removes it all.

Revision ID: 70edb1219965
Revises: a43aaf4edc5b
Create Date: 2026-12-29
"""
from datetime import datetime
from typing import Sequence, Union

import json

import sqlalchemy as sa
from alembic import op

revision: str = '70edb1219965'
down_revision: Union[str, None] = 'a43aaf4edc5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (title, owner, offset days, required, help, exit kinds or None for every kind): as app.services.exits.EXIT_STEPS_80
_STEPS = [
    ('Collect the building access cards', 'admin', 0, True, "Every building's access card or pass; hand them to Security.", None),
    ('Collect the company credit card and bank tokens', 'finance', 0, False, 'Cancel the card; the tokens go back to Finance.', None),
    ('Collect the toll pass', 'admin', 0, False, 'Return it to the highway authority, or transfer it.', None),
    ('Collect the name badge', 'admin', 0, False, None, None),
    ('Collect the parking pass or sticker', 'admin', 0, False, 'A parking pass from the assets register is listed under Assets to Return.', None),
    ('Collect the keys (office, desk or drawer, company vehicle)', 'admin', 0, False, None, None),
    ('Return the company vehicle', 'admin', 0, False, 'With its keys and papers; note the mileage and the condition.', None),
    ('Uniforms: logos cut off, or uniforms returned', 'stores', 0, False, None, None),
    ('Health card kept or destroyed', 'hr', 0, False, 'Kept while health cover runs on after the last day (Exit Settings); otherwise destroyed.', None),
    ('Cancel or transfer home security and vehicle tracking', 'security', 0, False, "Cancel the service, or transfer it to the person's own account when they ask.", None),
    ('Redundancy meeting with the manager', 'manager', -30, True, 'The manager tells the person first; set it on the exit page (Redundancy Meetings).', ['redundancy']),
    ('Redundancy meeting with HR', 'hr', -29, True, "After the manager's meeting: the redundancy package and the documents to come.", ['redundancy']),
    ('Separation checklist signed', 'hr', 0, False, 'Exits → the exit → Separation Checklist: the person signs for the items returned.', ['resignation', 'termination', 'end_of_contract', 'retirement', 'not_confirmed', 'other', 'redundancy']),
    ('Final documents e-mailed to the address on file', 'hr', 0, False, 'As well as posting them (Exits → the exit → E-mail Documents).', ['absconding']),
    ('All-staff notice shown and e-mailed', 'hr', 0, False, 'Exits → the exit → Show the Notice: the feed and an e-mail to all staff.', ['death']),
]
SEED = 'p14'                                   # marks the steps this migration added (downgrade removes only those)
_CATEGORIES = [("Parking pass", "PRK", 0, 11), ("Workspace", "WSP", 0, 12)]   # as app.services.assets.DEFAULT_CATEGORIES
_steps = sa.table('journey_steps', sa.column('id', sa.Integer), sa.column('template_id', sa.Integer),
                  sa.column('sort', sa.Integer), sa.column('title', sa.String), sa.column('owner', sa.String),
                  sa.column('offset_days', sa.Integer), sa.column('type', sa.String),
                  sa.column('required', sa.Boolean), sa.column('help', sa.String), sa.column('config', sa.JSON))
_cats = sa.table('asset_categories', sa.column('name', sa.String), sa.column('prefix', sa.String),
                 sa.column('life_years', sa.Integer), sa.column('owners', sa.JSON), sa.column('sort', sa.Integer),
                 sa.column('is_active', sa.Boolean), sa.column('created_at', sa.DateTime))


def _id():
    return sa.Column('id', sa.Integer, primary_key=True)


def _fk(name, table, ondelete=None, nullable=True):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f'{table}.id', ondelete=ondelete), nullable=nullable)


def _ix(table, *cols):
    for c in cols:
        op.create_index(f'ix_{table}_{c}', table, [c])


def _exit_steps(conn) -> None:
    for (tid,) in conn.execute(sa.text("SELECT id FROM journey_templates WHERE kind = 'exit'")).fetchall():
        top = conn.execute(sa.text("SELECT COALESCE(MAX(sort), 0) FROM journey_steps WHERE template_id = :t"),
                           {'t': tid}).scalar() or 0
        have = {r[0] for r in conn.execute(sa.text("SELECT title FROM journey_steps WHERE template_id = :t"),
                                           {'t': tid}).fetchall()}
        for i, (title, owner, offset, required, help_, kinds) in enumerate(_STEPS):
            if title not in have:
                conn.execute(_steps.insert().values(template_id=tid, sort=top + (i + 1) * 10, title=title, owner=owner,
                                                    offset_days=offset, type='checklist', required=required,
                                                    help=help_, config={**({'exit_kinds': kinds} if kinds else {}),
                                                                        'seed': SEED}))


def _categories(conn) -> None:
    """A company that already has categories gets the two new ones (an empty list is seeded with them by the app)."""
    names = {(r[0] or '').strip().lower() for r in conn.execute(sa.text("SELECT name FROM asset_categories"))}
    if not names:
        return
    for name, prefix, life, sort in _CATEGORIES:
        if name.lower() not in names:
            conn.execute(_cats.insert().values(name=name, prefix=prefix, life_years=life, owners=[], sort=sort,
                                               is_active=True, created_at=datetime.utcnow()))


def upgrade() -> None:
    op.create_table(
        'disclosure_forms', _id(),
        _fk('entity_id', 'legal_entities', 'CASCADE'),
        sa.Column('title', sa.String(160), nullable=False),
        sa.Column('intro', sa.Text, nullable=True),
        sa.Column('questions', sa.JSON, nullable=False),
        sa.Column('audience', sa.String(10), nullable=False),
        sa.Column('min_level', sa.Integer, nullable=True),
        sa.Column('people', sa.JSON, nullable=False),
        sa.Column('on_joining', sa.Boolean, nullable=False),
        sa.Column('yearly', sa.String(20), nullable=False),
        sa.Column('yearly_month', sa.Integer, nullable=True),
        sa.Column('yearly_day', sa.Integer, nullable=True),
        sa.Column('due_days', sa.Integer, nullable=False),
        sa.Column('remind_days', sa.Integer, nullable=False),
        sa.Column('is_active', sa.Boolean, nullable=False),
        _fk('created_by', 'employees', 'SET NULL'),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('updated_at', sa.DateTime, nullable=False))
    _ix('disclosure_forms', 'id', 'entity_id')
    op.create_table(
        'disclosure_rounds', _id(),
        _fk('form_id', 'disclosure_forms', 'CASCADE', nullable=False),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('key', sa.String(40), nullable=False),
        sa.Column('title', sa.String(160), nullable=False),
        sa.Column('opened_on', sa.Date, nullable=False),
        sa.Column('due_on', sa.Date, nullable=True),
        sa.Column('note', sa.String(500), nullable=True),
        _fk('opened_by', 'employees', 'SET NULL'),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.UniqueConstraint('form_id', 'key', name='uq_disclosure_round'))
    _ix('disclosure_rounds', 'id', 'form_id')
    op.create_table(
        'disclosure_answers', _id(),
        _fk('round_id', 'disclosure_rounds', 'CASCADE', nullable=False),
        _fk('form_id', 'disclosure_forms', 'CASCADE', nullable=False),
        _fk('employee_id', 'employees', 'CASCADE', nullable=False),
        sa.Column('status', sa.String(10), nullable=False),
        sa.Column('due_on', sa.Date, nullable=False),
        sa.Column('questions', sa.JSON, nullable=True),
        sa.Column('answers', sa.JSON, nullable=True),
        sa.Column('submitted_at', sa.DateTime, nullable=True),
        sa.Column('reminded_at', sa.DateTime, nullable=True),
        sa.Column('reminders', sa.Integer, nullable=False),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('updated_at', sa.DateTime, nullable=False),
        sa.UniqueConstraint('round_id', 'employee_id', name='uq_disclosure_answer'))
    _ix('disclosure_answers', 'id', 'round_id', 'form_id', 'employee_id', 'status')

    with op.batch_alter_table('channel_posts') as b:          # D1: several named posts on one vacancy
        b.add_column(sa.Column('channel_name', sa.String(80), nullable=False, server_default=''))
        b.drop_constraint('uq_channel_post', type_='unique')
        b.create_unique_constraint('uq_channel_post', ['vacancy_id', 'channel', 'channel_name'])
    with op.batch_alter_table('applications') as b:
        b.add_column(sa.Column('selection_call', sa.JSON, nullable=True))
    with op.batch_alter_table('pay_grades') as b:
        b.add_column(sa.Column('level', sa.Integer, nullable=True))
    with op.batch_alter_table('exit_cases') as b:
        b.add_column(sa.Column('meetings', sa.JSON, nullable=True))
    with op.batch_alter_table('exit_alerts') as b:
        b.add_column(sa.Column('confirmations', sa.JSON, nullable=True))

    conn = op.get_bind()
    _exit_steps(conn)
    _categories(conn)


def downgrade() -> None:
    conn = op.get_bind()
    titles = {t[0] for t in _STEPS}
    for sid, title, config in conn.execute(sa.text(
            "SELECT s.id, s.title, s.config FROM journey_steps s JOIN journey_templates t ON t.id = s.template_id "
            "WHERE t.kind = 'exit'")).fetchall():
        cfg = json.loads(config) if isinstance(config, str) else config
        if title in titles and isinstance(cfg, dict) and cfg.get('seed') == SEED:
            conn.execute(sa.text("DELETE FROM journey_steps WHERE id = :i"), {'i': sid})
    for name, _p, _l, _s in _CATEGORIES:
        conn.execute(sa.text("DELETE FROM asset_categories WHERE name = :n AND id NOT IN "
                             "(SELECT category_id FROM assets)"), {'n': name})
    with op.batch_alter_table('exit_alerts') as b:
        b.drop_column('confirmations')
    with op.batch_alter_table('exit_cases') as b:
        b.drop_column('meetings')
    with op.batch_alter_table('pay_grades') as b:
        b.drop_column('level')
    with op.batch_alter_table('applications') as b:
        b.drop_column('selection_call')
    op.execute("DELETE FROM channel_posts WHERE channel_name <> ''")
    with op.batch_alter_table('channel_posts') as b:
        b.drop_constraint('uq_channel_post', type_='unique')
        b.create_unique_constraint('uq_channel_post', ['vacancy_id', 'channel'])
        b.drop_column('channel_name')
    op.drop_table('disclosure_answers')
    op.drop_table('disclosure_rounds')
    op.drop_table('disclosure_forms')
