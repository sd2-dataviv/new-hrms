"""Phase 6 A: legal entities, divisions, scoped HR, ID documents

- legal_entities: a company per country (currency, timezone, weekend, payroll pack).
- divisions: business units of an entity.
- hr_scopes: which entities / divisions an HR Head sees (none = Group HR, all).
- employee_id_documents: passport, visa, Emirates ID / Iqama, work permit, ... with expiry.
- locations.entity_id, employees.division_id, shifts.entity_id, payroll_records.currency.

Existing data: one default entity (India, INR) is created and every site joins
it, so nothing changes for the current installation.

Revision ID: a3b4c5d6e7f9
Revises: f2a3b4c5d6e8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a3b4c5d6e7f9'
down_revision: Union[str, None] = 'f2a3b4c5d6e8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def _company_name() -> str:
    try:
        from app.core.config import settings
        return (settings.COMPANY_NAME or "").strip() or "Main company"
    except Exception:  # pragma: no cover
        return "Main company"


def upgrade() -> None:
    op.create_table(
        'legal_entities',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('legal_name', sa.String(length=200), nullable=True),
        sa.Column('country', sa.String(length=2), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('timezone', sa.String(length=64), nullable=False),
        sa.Column('weekend_days', sa.JSON(), nullable=False),
        sa.Column('payroll_pack', sa.String(length=10), nullable=False),
        sa.Column('registration', sa.JSON(), nullable=False),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('is_default', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_index('ix_legal_entities_id', 'legal_entities', ['id'])
    op.create_table(
        'divisions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('code', sa.String(length=20), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('entity_id', 'name', name='uq_division_name'),
    )
    op.create_index('ix_divisions_id', 'divisions', ['id'])
    op.create_index('ix_divisions_entity_id', 'divisions', ['entity_id'])
    op.create_table(
        'hr_scopes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=False),
        sa.Column('division_id', sa.Integer(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['division_id'], ['divisions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id', 'entity_id', 'division_id', name='uq_hr_scope'),
    )
    op.create_index('ix_hr_scopes_id', 'hr_scopes', ['id'])
    op.create_index('ix_hr_scopes_employee_id', 'hr_scopes', ['employee_id'])
    op.create_table(
        'employee_id_documents',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('number', sa.String(length=60), nullable=True),
        sa.Column('issuing_country', sa.String(length=2), nullable=True),
        sa.Column('issue_date', sa.Date(), nullable=True),
        sa.Column('expiry_date', sa.Date(), nullable=True),
        sa.Column('notes', sa.String(length=300), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_employee_id_documents_id', 'employee_id_documents', ['id'])
    op.create_index('ix_employee_id_documents_employee_id', 'employee_id_documents', ['employee_id'])
    op.create_index('ix_employee_id_documents_expiry_date', 'employee_id_documents', ['expiry_date'])

    with op.batch_alter_table('locations') as b:
        b.add_column(sa.Column('entity_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_locations_entity', 'legal_entities', ['entity_id'], ['id'], ondelete='RESTRICT')
        b.create_index('ix_locations_entity_id', ['entity_id'])
    with op.batch_alter_table('employees') as b:
        b.add_column(sa.Column('division_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_employees_division', 'divisions', ['division_id'], ['id'], ondelete='SET NULL')
        b.create_index('ix_employees_division_id', ['division_id'])
    with op.batch_alter_table('shifts') as b:
        b.add_column(sa.Column('entity_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_shifts_entity', 'legal_entities', ['entity_id'], ['id'], ondelete='CASCADE')
        b.create_index('ix_shifts_entity_id', ['entity_id'])
    with op.batch_alter_table('payroll_records') as b:
        b.add_column(sa.Column('currency', sa.String(length=3), nullable=True))

    # The existing installation becomes one India entity
    conn = op.get_bind()
    entities = sa.table('legal_entities', sa.column('id'), sa.column('name'), sa.column('country'),
                        sa.column('currency'), sa.column('timezone'), sa.column('weekend_days', sa.JSON),
                        sa.column('payroll_pack'), sa.column('registration', sa.JSON), sa.column('is_default'),
                        sa.column('is_active'))
    conn.execute(entities.insert().values(name=f"{_company_name()} (India)"[:120], country='IN', currency='INR',
                                          timezone='Asia/Kolkata', weekend_days=[6], payroll_pack='india',
                                          registration={}, is_default=True, is_active=True))
    ent_id = conn.execute(sa.text("SELECT id FROM legal_entities WHERE is_default")).scalar()
    conn.execute(sa.text("UPDATE locations SET entity_id = :e"), {"e": ent_id})
    conn.execute(sa.text("UPDATE payroll_records SET currency = 'INR'"))


def downgrade() -> None:
    with op.batch_alter_table('payroll_records') as b:
        b.drop_column('currency')
    with op.batch_alter_table('shifts') as b:
        b.drop_index('ix_shifts_entity_id')
        b.drop_constraint('fk_shifts_entity', type_='foreignkey')
        b.drop_column('entity_id')
    with op.batch_alter_table('employees') as b:
        b.drop_index('ix_employees_division_id')
        b.drop_constraint('fk_employees_division', type_='foreignkey')
        b.drop_column('division_id')
    with op.batch_alter_table('locations') as b:
        b.drop_index('ix_locations_entity_id')
        b.drop_constraint('fk_locations_entity', type_='foreignkey')
        b.drop_column('entity_id')
    for table, idx in (('employee_id_documents', ('ix_employee_id_documents_expiry_date',
                                                  'ix_employee_id_documents_employee_id',
                                                  'ix_employee_id_documents_id')),
                       ('hr_scopes', ('ix_hr_scopes_employee_id', 'ix_hr_scopes_id')),
                       ('divisions', ('ix_divisions_entity_id', 'ix_divisions_id')),
                       ('legal_entities', ('ix_legal_entities_id',))):
        for i in idx:
            op.drop_index(i, table_name=table)
        op.drop_table(table)


