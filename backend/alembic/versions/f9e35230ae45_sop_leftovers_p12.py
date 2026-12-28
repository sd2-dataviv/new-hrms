"""§78 (§66 phase 12): approval routes, per-case access, the audit hash chain, review approval stages and versions,
bank statements, recruitment campaigns and the live video gateway. Additive; nothing changes until HR uses it.

Revision ID: f9e35230ae45
Revises: 1a9a4798ecac
Create Date: 2026-12-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f9e35230ae45'
down_revision: Union[str, None] = '1a9a4798ecac'   # §77, at the merge
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# the chain's trim anchors are append-only like the audit log (§72's function); the runtime login may only add
ANCHORS_APPEND_ONLY = """
CREATE TRIGGER audit_chain_anchors_append_only BEFORE UPDATE OR DELETE ON audit_chain_anchors
  FOR EACH ROW EXECUTE FUNCTION hrms_audit_append_only();
CREATE TRIGGER audit_chain_anchors_no_truncate BEFORE TRUNCATE ON audit_chain_anchors
  FOR EACH STATEMENT EXECUTE FUNCTION hrms_audit_append_only();
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hrms_runtime') THEN
    EXECUTE 'REVOKE UPDATE, DELETE, TRUNCATE ON audit_chain_anchors FROM hrms_runtime';
  END IF;
END $$;
"""
WHO = dict(ondelete='SET NULL')


def _people(*cols):
    return [sa.ForeignKeyConstraint([c], ['employees.id'], **WHO) for c in cols]


def upgrade() -> None:
    pg = op.get_bind().dialect.name == 'postgresql'

    # H. the audit hash chain (ADR 0019): two columns, a fork-proof index, trim anchors
    op.add_column('audit_logs', sa.Column('prev_hash', sa.String(length=64), nullable=True))
    op.add_column('audit_logs', sa.Column('row_hash', sa.String(length=64), nullable=True))
    op.create_index('uq_audit_logs_prev_hash', 'audit_logs', ['prev_hash'], unique=True,
                    postgresql_where=sa.text('prev_hash IS NOT NULL'), sqlite_where=sa.text('prev_hash IS NOT NULL'))
    op.create_table('audit_chain_anchors',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('trimmed_before', sa.DateTime(), nullable=False),
                    sa.Column('rows', sa.Integer(), nullable=False),
                    sa.Column('links', sa.JSON(), nullable=False),
                    sa.Column('created_at', sa.DateTime(), nullable=False),
                    sa.PrimaryKeyConstraint('id'))
    if pg:
        op.execute(ANCHORS_APPEND_ONLY)

    # A. approval routes (ADR 0017) and the steps a request keeps
    op.create_table('approval_routes',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('kind', sa.String(length=20), nullable=False),
                    sa.Column('entity_id', sa.Integer(), nullable=True),
                    sa.Column('name', sa.String(length=120), nullable=False),
                    sa.Column('conditions', sa.JSON(), nullable=False),
                    sa.Column('steps', sa.JSON(), nullable=False),
                    sa.Column('priority', sa.Integer(), nullable=False),
                    sa.Column('active', sa.Boolean(), nullable=False),
                    sa.Column('created_by', sa.Integer(), nullable=True),
                    sa.Column('created_at', sa.DateTime(), nullable=False),
                    sa.Column('updated_by', sa.Integer(), nullable=True),
                    sa.Column('updated_at', sa.DateTime(), nullable=True),
                    *_people('created_by', 'updated_by'),
                    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
                    sa.PrimaryKeyConstraint('id'))
    op.create_index(op.f('ix_approval_routes_entity_id'), 'approval_routes', ['entity_id'], unique=False)
    op.create_index(op.f('ix_approval_routes_id'), 'approval_routes', ['id'], unique=False)
    op.create_index(op.f('ix_approval_routes_kind'), 'approval_routes', ['kind'], unique=False)
    op.create_table('approval_flows',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('kind', sa.String(length=20), nullable=False),
                    sa.Column('item_id', sa.Integer(), nullable=False),
                    sa.Column('employee_id', sa.Integer(), nullable=False),
                    sa.Column('route_id', sa.Integer(), nullable=True),
                    sa.Column('route_name', sa.String(length=120), nullable=False),
                    sa.Column('steps', sa.JSON(), nullable=False),
                    sa.Column('step', sa.Integer(), nullable=False),
                    sa.Column('history', sa.JSON(), nullable=False),
                    sa.Column('since', sa.DateTime(), nullable=False),
                    sa.Column('status', sa.String(length=12), nullable=False),
                    sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
                    sa.ForeignKeyConstraint(['route_id'], ['approval_routes.id'], ondelete='SET NULL'),
                    sa.PrimaryKeyConstraint('id'),
                    sa.UniqueConstraint('kind', 'item_id', name='uq_approval_flow'))
    for col in ('employee_id', 'id', 'route_id', 'status'):
        op.create_index(op.f(f'ix_approval_flows_{col}'), 'approval_flows', [col], unique=False)

    # C. per-case access (ADR 0018)
    op.create_table('case_restrictions',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('kind', sa.String(length=12), nullable=False),
                    sa.Column('case_id', sa.Integer(), nullable=False),
                    sa.Column('people', sa.JSON(), nullable=False),
                    sa.Column('reason', sa.String(length=500), nullable=False),
                    sa.Column('created_by', sa.Integer(), nullable=True),
                    sa.Column('created_at', sa.DateTime(), nullable=False),
                    sa.Column('updated_by', sa.Integer(), nullable=True),
                    sa.Column('updated_at', sa.DateTime(), nullable=False),
                    *_people('created_by', 'updated_by'),
                    sa.PrimaryKeyConstraint('id'),
                    sa.UniqueConstraint('kind', 'case_id', name='uq_case_restriction'))
    op.create_index(op.f('ix_case_restrictions_id'), 'case_restrictions', ['id'], unique=False)

    # V. review approval stages and versions of drafts
    op.add_column('review_templates', sa.Column('stages', sa.JSON(), nullable=True))
    op.add_column('review_forms', sa.Column('approval_step', sa.Integer(), nullable=True))
    op.add_column('review_forms', sa.Column('approval_history', sa.JSON(), nullable=True))
    op.create_table('review_form_versions',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('form_id', sa.Integer(), nullable=False),
                    sa.Column('part', sa.String(length=8), nullable=False),
                    sa.Column('number', sa.Integer(), nullable=False),
                    sa.Column('data', sa.JSON(), nullable=False),
                    sa.Column('action', sa.String(length=10), nullable=False),
                    sa.Column('by_id', sa.Integer(), nullable=True),
                    sa.Column('at', sa.DateTime(), nullable=False),
                    sa.ForeignKeyConstraint(['by_id'], ['employees.id'], **WHO),
                    sa.ForeignKeyConstraint(['form_id'], ['review_forms.id'], ondelete='CASCADE'),
                    sa.PrimaryKeyConstraint('id'),
                    sa.UniqueConstraint('form_id', 'part', 'number', name='uq_review_form_version'))
    op.create_index(op.f('ix_review_form_versions_id'), 'review_form_versions', ['id'], unique=False)

    # B. bank statements and how a batch was sent
    op.add_column('payout_batches', sa.Column('sent_how', sa.String(length=12), nullable=True))
    op.create_table('bank_statements',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('entity_id', sa.Integer(), nullable=True),
                    sa.Column('file_name', sa.String(length=200), nullable=True),
                    sa.Column('format', sa.String(length=8), nullable=False),
                    sa.Column('sha256', sa.String(length=64), nullable=False),
                    sa.Column('file_path', sa.String(length=300), nullable=True),
                    sa.Column('account_masked', sa.String(length=40), nullable=True),
                    sa.Column('currency', sa.String(length=3), nullable=True),
                    sa.Column('period_from', sa.Date(), nullable=True),
                    sa.Column('period_to', sa.Date(), nullable=True),
                    sa.Column('opening_balance', sa.Numeric(precision=16, scale=3), nullable=True),
                    sa.Column('closing_balance', sa.Numeric(precision=16, scale=3), nullable=True),
                    sa.Column('rows', sa.Integer(), nullable=False),
                    sa.Column('added', sa.Integer(), nullable=False),
                    sa.Column('duplicates', sa.Integer(), nullable=False),
                    sa.Column('matched', sa.Integer(), nullable=False),
                    sa.Column('uploaded_by', sa.Integer(), nullable=True),
                    sa.Column('uploaded_at', sa.DateTime(), nullable=False),
                    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='SET NULL'),
                    *_people('uploaded_by'),
                    sa.PrimaryKeyConstraint('id'),
                    sa.UniqueConstraint('entity_id', 'sha256', name='uq_bank_statement_file'))
    op.create_index(op.f('ix_bank_statements_entity_id'), 'bank_statements', ['entity_id'], unique=False)
    op.create_index(op.f('ix_bank_statements_id'), 'bank_statements', ['id'], unique=False)
    op.create_table('bank_statement_entries',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('statement_id', sa.Integer(), nullable=False),
                    sa.Column('entity_id', sa.Integer(), nullable=True),
                    sa.Column('value_date', sa.Date(), nullable=False),
                    sa.Column('direction', sa.String(length=6), nullable=False),
                    sa.Column('amount', sa.Numeric(precision=16, scale=3), nullable=False),
                    sa.Column('currency', sa.String(length=3), nullable=True),
                    sa.Column('reference', sa.String(length=120), nullable=True),
                    sa.Column('narration', sa.String(length=500), nullable=True),
                    sa.Column('balance', sa.Numeric(precision=16, scale=3), nullable=True),
                    sa.Column('fingerprint', sa.String(length=64), nullable=False),
                    sa.Column('match_kind', sa.String(length=8), nullable=False),
                    sa.Column('payout_line_id', sa.Integer(), nullable=True),
                    sa.Column('batch_id', sa.Integer(), nullable=True),
                    sa.Column('match_rule', sa.String(length=10), nullable=True),
                    sa.Column('changes', sa.JSON(), nullable=True),
                    sa.Column('matched_by', sa.Integer(), nullable=True),
                    sa.Column('matched_at', sa.DateTime(), nullable=True),
                    sa.Column('note', sa.String(length=300), nullable=True),
                    sa.Column('created_at', sa.DateTime(), nullable=False),
                    sa.ForeignKeyConstraint(['batch_id'], ['payout_batches.id'], ondelete='SET NULL'),
                    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='SET NULL'),
                    *_people('matched_by'),
                    sa.ForeignKeyConstraint(['payout_line_id'], ['payout_lines.id'], ondelete='SET NULL'),
                    sa.ForeignKeyConstraint(['statement_id'], ['bank_statements.id'], ondelete='CASCADE'),
                    sa.PrimaryKeyConstraint('id'),
                    sa.UniqueConstraint('fingerprint'))
    for col in ('batch_id', 'entity_id', 'id', 'match_kind', 'payout_line_id', 'statement_id', 'value_date'):
        op.create_index(op.f(f'ix_bank_statement_entries_{col}'), 'bank_statement_entries', [col], unique=False)

    # K. recruitment campaigns
    op.create_table('recruit_campaigns',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('entity_id', sa.Integer(), nullable=False),
                    sa.Column('name', sa.String(length=120), nullable=False),
                    sa.Column('purpose', sa.String(length=1000), nullable=True),
                    sa.Column('starts_on', sa.Date(), nullable=False),
                    sa.Column('ends_on', sa.Date(), nullable=False),
                    sa.Column('budget', sa.Float(), nullable=True),
                    sa.Column('channel_budget', sa.JSON(), nullable=True),
                    sa.Column('currency', sa.String(length=3), nullable=False),
                    sa.Column('status', sa.String(length=10), nullable=False),
                    sa.Column('owner_id', sa.Integer(), nullable=True),
                    sa.Column('close_posts', sa.Boolean(), nullable=False),
                    sa.Column('date_changes', sa.JSON(), nullable=True),
                    sa.Column('started_at', sa.DateTime(), nullable=True),
                    sa.Column('ended_at', sa.DateTime(), nullable=True),
                    sa.Column('created_by', sa.Integer(), nullable=True),
                    sa.Column('created_at', sa.DateTime(), nullable=False),
                    sa.Column('updated_by', sa.Integer(), nullable=True),
                    sa.Column('updated_at', sa.DateTime(), nullable=False),
                    *_people('created_by', 'owner_id', 'updated_by'),
                    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
                    sa.PrimaryKeyConstraint('id'))
    for col in ('ends_on', 'entity_id', 'id', 'status'):
        op.create_index(op.f(f'ix_recruit_campaigns_{col}'), 'recruit_campaigns', [col], unique=False)
    op.create_table('recruit_campaign_vacancies',
                    sa.Column('id', sa.Integer(), nullable=False),
                    sa.Column('campaign_id', sa.Integer(), nullable=False),
                    sa.Column('vacancy_id', sa.Integer(), nullable=False),
                    sa.Column('added_by', sa.Integer(), nullable=True),
                    sa.Column('added_at', sa.DateTime(), nullable=False),
                    *_people('added_by'),
                    sa.ForeignKeyConstraint(['campaign_id'], ['recruit_campaigns.id'], ondelete='CASCADE'),
                    sa.ForeignKeyConstraint(['vacancy_id'], ['vacancies.id'], ondelete='CASCADE'),
                    sa.PrimaryKeyConstraint('id'),
                    sa.UniqueConstraint('campaign_id', 'vacancy_id', name='uq_recruit_campaign_vacancy'))
    for col in ('campaign_id', 'id', 'vacancy_id'):
        op.create_index(op.f(f'ix_recruit_campaign_vacancies_{col}'), 'recruit_campaign_vacancies', [col], unique=False)
    op.add_column('applications', sa.Column('campaign_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_applications_campaign_id'), 'applications', ['campaign_id'], unique=False)
    op.create_foreign_key('fk_applications_campaign_id', 'applications', 'recruit_campaigns', ['campaign_id'], ['id'],
                          ondelete='SET NULL')

    # L. live video from a site gateway (ADR 0020)
    op.add_column('face_servers', sa.Column('gateway_url', sa.String(length=300), nullable=True))
    op.add_column('face_servers', sa.Column('gateway_secret_enc', sa.Text(), nullable=True))
    op.add_column('cameras', sa.Column('live_path', sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column('cameras', 'live_path')
    op.drop_column('face_servers', 'gateway_secret_enc')
    op.drop_column('face_servers', 'gateway_url')

    op.drop_constraint('fk_applications_campaign_id', 'applications', type_='foreignkey')
    op.drop_index(op.f('ix_applications_campaign_id'), table_name='applications')
    op.drop_column('applications', 'campaign_id')
    op.drop_table('recruit_campaign_vacancies')
    op.drop_table('recruit_campaigns')

    op.drop_table('bank_statement_entries')
    op.drop_table('bank_statements')
    op.drop_column('payout_batches', 'sent_how')

    op.drop_table('review_form_versions')
    op.drop_column('review_forms', 'approval_history')
    op.drop_column('review_forms', 'approval_step')
    op.drop_column('review_templates', 'stages')

    op.drop_table('case_restrictions')
    op.drop_table('approval_flows')
    op.drop_table('approval_routes')

    op.drop_table('audit_chain_anchors')          # its triggers go with it
    op.drop_index('uq_audit_logs_prev_hash', table_name='audit_logs')
    op.drop_column('audit_logs', 'row_hash')
    op.drop_column('audit_logs', 'prev_hash')
