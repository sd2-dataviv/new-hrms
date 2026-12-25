"""§66 phase 7: incentive plans (plans, versions, measures, runs, lines) and payroll-to-bank controls (pay date,
the file made once with its hash, the bank's response, Gulf batches); who computed and sent a payslip
(2026-12-25)

Revision ID: d6f8b0c2e4a7
Revises: b8d0f2a4c6e8

Built as c4e6a8b0d2f4, renamed at the merge into main (§72 had the same id). It runs before §72's
migration, whose sealing then also covers the Gulf IBANs moved into company_bank_accounts here.
"""
import json
from datetime import date, datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd6f8b0c2e4a7'
down_revision: Union[str, None] = 'b8d0f2a4c6e8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MONEY = sa.Numeric(16, 3)
GULF = ("uae", "ksa", "qatar", "kuwait", "oman", "bahrain")
# as app.services.payouts.LIMITS: (per person, per batch) in the company's currency
LIMITS = {"KWD": (5_000.0, 200_000.0), "BHD": (5_000.0, 200_000.0), "OMR": (5_000.0, 200_000.0)}
GULF_LIMITS = (50_000.0, 2_000_000.0)
SWITCH_KEY = "incentive_production_from"      # as app.services.incentives.SWITCH_KEY


def _emp_fk(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True)


def upgrade() -> None:
    op.create_table(
        'incentive_plans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('legal_entities.id', ondelete='SET NULL'), nullable=True),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('code', sa.String(30), nullable=False, unique=True),
        sa.Column('cadence', sa.String(12), nullable=False),
        sa.Column('year_start_month', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(3), nullable=False),
        sa.Column('kind', sa.String(12), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        _emp_fk('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_incentive_plans_id', 'incentive_plans', ['id'])
    op.create_index('ix_incentive_plans_entity_id', 'incentive_plans', ['entity_id'])
    op.create_table(
        'incentive_plan_versions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('incentive_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('eligibility', sa.JSON(), nullable=False),
        sa.Column('measures', sa.JSON(), nullable=False),
        sa.Column('formula', sa.JSON(), nullable=False),
        sa.Column('budget', MONEY, nullable=True),
        sa.Column('locked_at', sa.DateTime(), nullable=True),
        _emp_fk('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('plan_id', 'version', name='uq_incentive_version'),
        sa.UniqueConstraint('plan_id', 'effective_from', name='uq_incentive_version_from'),
    )
    op.create_index('ix_incentive_plan_versions_id', 'incentive_plan_versions', ['id'])
    op.create_index('ix_incentive_plan_versions_plan_id', 'incentive_plan_versions', ['plan_id'])
    op.create_table(
        'incentive_measures',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('incentive_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('period_start', sa.Date(), nullable=False),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('measure_key', sa.String(30), nullable=False),
        sa.Column('value', MONEY, nullable=False),
        sa.Column('source', sa.String(10), nullable=False),
        _emp_fk('entered_by'),
        sa.Column('entered_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('plan_id', 'period_start', 'employee_id', 'measure_key', name='uq_incentive_measure'),
    )
    op.create_index('ix_incentive_measures_id', 'incentive_measures', ['id'])
    op.create_index('ix_incentive_measures_plan_id', 'incentive_measures', ['plan_id'])
    op.create_index('ix_incentive_measures_employee_id', 'incentive_measures', ['employee_id'])
    op.create_table(
        'incentive_runs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('incentive_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version_id', sa.Integer(), sa.ForeignKey('incentive_plan_versions.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('period_start', sa.Date(), nullable=False),
        sa.Column('period_end', sa.Date(), nullable=False),
        sa.Column('pay_year', sa.Integer(), nullable=False),
        sa.Column('pay_month', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('corrects_run_id', sa.Integer(), sa.ForeignKey('incentive_runs.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('status', sa.String(10), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('total', MONEY, nullable=False),
        sa.Column('exceptions', sa.Integer(), nullable=False),
        sa.Column('over_budget', sa.Boolean(), nullable=False),
        sa.Column('note', sa.String(500), nullable=True),
        sa.Column('inputs_sha256', sa.String(64), nullable=True),
        _emp_fk('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        _emp_fk('calculated_by'),
        sa.Column('calculated_at', sa.DateTime(), nullable=True),
        _emp_fk('submitted_by'),
        sa.Column('submitted_at', sa.DateTime(), nullable=True),
        _emp_fk('approved_by'),
        sa.Column('approved_at', sa.DateTime(), nullable=True),
        sa.Column('return_note', sa.String(500), nullable=True),
    )
    op.create_index('ix_incentive_runs_id', 'incentive_runs', ['id'])
    op.create_index('ix_incentive_runs_plan_id', 'incentive_runs', ['plan_id'])
    op.create_index('ix_incentive_runs_status', 'incentive_runs', ['status'])
    op.create_table(
        'incentive_lines',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('run_id', sa.Integer(), sa.ForeignKey('incentive_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.Column('eligible', sa.Boolean(), nullable=False),
        sa.Column('why_not', sa.String(300), nullable=True),
        sa.Column('measures', sa.JSON(), nullable=True),
        sa.Column('base', sa.JSON(), nullable=True),
        sa.Column('raw_amount', MONEY, nullable=False),
        sa.Column('amount', MONEY, nullable=False),
        sa.Column('flags', sa.JSON(), nullable=True),
        sa.Column('note', sa.String(300), nullable=True),
        _emp_fk('changed_by'),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('pay_input_id', sa.Integer(), sa.ForeignKey('pay_inputs.id', ondelete='SET NULL'), nullable=True),
    )
    op.create_index('ix_incentive_lines_id', 'incentive_lines', ['id'])
    op.create_index('ix_incentive_lines_run_id', 'incentive_lines', ['run_id'])
    op.create_index('ix_incentive_lines_employee_id', 'incentive_lines', ['employee_id'])
    op.create_index('ix_incentive_lines_pay_input_id', 'incentive_lines', ['pay_input_id'])
    op.create_table(
        'payout_responses',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('batch_id', sa.Integer(), sa.ForeignKey('payout_batches.id', ondelete='CASCADE'), nullable=False),
        sa.Column('file_name', sa.String(200), nullable=True),
        sa.Column('file_path', sa.String(300), nullable=True),
        sa.Column('file_sha256', sa.String(64), nullable=True),
        sa.Column('rows', sa.Integer(), nullable=False),
        sa.Column('paid', sa.Integer(), nullable=False),
        sa.Column('failed', sa.Integer(), nullable=False),
        sa.Column('settled', sa.Integer(), nullable=False),
        sa.Column('unmatched', sa.JSON(), nullable=True),
        sa.Column('rejected_all', sa.Boolean(), nullable=False),
        _emp_fk('uploaded_by'),
        sa.Column('uploaded_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_payout_responses_id', 'payout_responses', ['id'])
    op.create_index('ix_payout_responses_batch_id', 'payout_responses', ['batch_id'])

    op.add_column('payout_batches', sa.Column('currency', sa.String(3), nullable=False, server_default='INR'))
    op.add_column('payout_batches', sa.Column('pay_date', sa.Date(), nullable=True))
    op.add_column('payout_batches', sa.Column('file_path', sa.String(300), nullable=True))
    op.add_column('payout_batches', sa.Column('file_sha256', sa.String(64), nullable=True))
    op.add_column('payout_batches', sa.Column('file_size', sa.Integer(), nullable=True))
    op.add_column('payout_batches', sa.Column('file_rows', sa.Integer(), nullable=True))
    op.add_column('payout_batches', sa.Column('file_total', sa.Float(), nullable=True))
    op.add_column('payout_batches', sa.Column('file_generated_at', sa.DateTime(), nullable=True))
    op.add_column('payout_batches', _emp_fk('file_generated_by'))
    op.add_column('payout_batches', sa.Column('rejected_at', sa.DateTime(), nullable=True))
    op.add_column('payout_batches', sa.Column('rejected_reason', sa.String(300), nullable=True))
    op.add_column('payout_lines', sa.Column('bank_code', sa.String(20), nullable=True))
    op.add_column('bank_file_layouts', sa.Column('response', sa.JSON(), nullable=True))
    for table in ('payroll_records', 'offcycle_runs'):
        op.add_column(table, _emp_fk('computed_by'))
        op.add_column(table, _emp_fk('sent_by'))
        op.add_column(table, sa.Column('sent_at', sa.DateTime(), nullable=True))

    bind = op.get_bind()
    _gulf_accounts(bind)
    _production_plans(bind)


def _gulf_accounts(bind) -> None:
    """The Gulf companies' paying IBAN and layout move from the app setting into company_bank_accounts."""
    row = bind.execute(sa.text("SELECT value FROM app_settings WHERE key = 'gulf_bank_files'")).first()
    try:
        saved = json.loads(row[0]) if row and row[0] else {}
    except ValueError:
        saved = {}
    now = datetime.utcnow()
    for ent_id, cur, pack in bind.execute(sa.text("SELECT id, currency, payroll_pack FROM legal_entities")):
        if pack not in GULF:
            continue
        s = saved.get(str(ent_id)) or {}
        if bind.execute(sa.text("SELECT id FROM company_bank_accounts WHERE entity_id = :e"), {"e": ent_id}).first():
            continue
        person, batch = LIMITS.get((cur or "").upper(), GULF_LIMITS)
        bind.execute(sa.text(
            "INSERT INTO company_bank_accounts (entity_id, account_number, layout_id, provider, rzp_mode, "
            "per_person_limit, per_batch_limit, verify_accounts, updated_at) "
            "VALUES (:e, :a, :l, 'none', 'test', :p, :b, :v, :t)"),
            {"e": ent_id, "a": s.get("debit_iban") or None, "l": s.get("layout_id") or None, "p": person,
             "b": batch, "v": False, "t": now})


def _production_plans(bind) -> None:
    """From this month the shop floor's above-target incentive is paid only from an approved run: a Production
    Incentive plan per company that has piece rates with an incentive rate."""
    start = date.today().replace(day=1)
    if bind.execute(sa.text("SELECT key FROM app_settings WHERE key = :k"), {"k": SWITCH_KEY}).first() is None:
        bind.execute(sa.text("INSERT INTO app_settings (key, value, updated_at) VALUES (:k, :v, :t)"),
                     {"k": SWITCH_KEY, "v": start.isoformat(), "t": datetime.utcnow()})
    ents = {i: (c, p) for i, c, p in bind.execute(sa.text("SELECT id, currency, payroll_pack FROM legal_entities"))}
    now = datetime.utcnow()
    rows = bind.execute(sa.text("SELECT DISTINCT entity_id FROM piece_rates WHERE incentive_rate > 0")).fetchall()
    for (ent_id,) in rows:
        cur, pack = ents.get(ent_id, ("INR", "india"))
        code = "PRODUCTION" if ent_id is None else f"PRODUCTION-{ent_id}"
        if bind.execute(sa.text("SELECT id FROM incentive_plans WHERE code = :c"), {"c": code}).first():
            continue
        plan_id = bind.execute(sa.text(
            "INSERT INTO incentive_plans (entity_id, name, code, cadence, year_start_month, currency, kind, "
            "is_active, created_at) VALUES (:e, 'Production Incentive', :c, 'monthly', :y, :cur, 'production', "
            ":a, :t) RETURNING id"),
            {"e": ent_id, "c": code, "y": 4 if pack == "india" else 1, "cur": cur or "INR", "a": True,
             "t": now}).scalar()
        bind.execute(sa.text(
            "INSERT INTO incentive_plan_versions (plan_id, version, effective_from, eligibility, measures, formula, "
            "created_at) VALUES (:p, 1, :f, :el, :m, :fo, :t)").bindparams(
            sa.bindparam("el", type_=sa.JSON), sa.bindparam("m", type_=sa.JSON), sa.bindparam("fo", type_=sa.JSON)),
            {"p": plan_id, "f": start, "t": now,
             "el": {"pay_basis": ["monthly", "daily", "hourly"]},
             "m": [{"key": "production", "name": "Production above target", "source": "production", "unit": "money"}],
             "fo": {"parts": [{"kind": "production", "measure": "production"}], "cap": None, "min_payout": 0,
                    "prorate": "full"}})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM app_settings WHERE key = :k"), {"k": SWITCH_KEY})
    for table in ('payroll_records', 'offcycle_runs'):
        op.drop_column(table, 'sent_at')
        op.drop_column(table, 'sent_by')
        op.drop_column(table, 'computed_by')
    op.drop_column('bank_file_layouts', 'response')
    op.drop_column('payout_lines', 'bank_code')
    for col in ('rejected_reason', 'rejected_at', 'file_generated_by', 'file_generated_at', 'file_total', 'file_rows',
                'file_size', 'file_sha256', 'file_path', 'pay_date', 'currency'):
        op.drop_column('payout_batches', col)
    op.drop_index('ix_payout_responses_batch_id', table_name='payout_responses')
    op.drop_index('ix_payout_responses_id', table_name='payout_responses')
    op.drop_table('payout_responses')
    for ix in ('pay_input_id', 'employee_id', 'run_id', 'id'):
        op.drop_index(f'ix_incentive_lines_{ix}', table_name='incentive_lines')
    op.drop_table('incentive_lines')
    for ix in ('status', 'plan_id', 'id'):
        op.drop_index(f'ix_incentive_runs_{ix}', table_name='incentive_runs')
    op.drop_table('incentive_runs')
    for ix in ('employee_id', 'plan_id', 'id'):
        op.drop_index(f'ix_incentive_measures_{ix}', table_name='incentive_measures')
    op.drop_table('incentive_measures')
    for ix in ('plan_id', 'id'):
        op.drop_index(f'ix_incentive_plan_versions_{ix}', table_name='incentive_plan_versions')
    op.drop_table('incentive_plan_versions')
    for ix in ('entity_id', 'id'):
        op.drop_index(f'ix_incentive_plans_{ix}', table_name='incentive_plans')
    op.drop_table('incentive_plans')
