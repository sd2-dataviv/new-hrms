"""Roadmap 33: gate passes, visitors, material passes; employees.gate_location_id (2026-12-02)

Revision ID: a3c8e1f5d7b9
Revises: f1a7c3e9b2d4
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a3c8e1f5d7b9'
down_revision: Union[str, None] = 'f1a7c3e9b2d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _ix(table, *cols):
    for c in cols:
        op.create_index(op.f(f'ix_{table}_{c}'), table, [c], unique=False)


def _by(*cols):
    return [sa.ForeignKeyConstraint([c], ['employees.id'], ondelete='SET NULL') for c in cols]


def upgrade() -> None:
    op.add_column('employees', sa.Column('gate_location_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_employees_gate_location', 'employees', 'locations', ['gate_location_id'], ['id'],
                          ondelete='SET NULL')
    op.create_table(
        'gate_passes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=True),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('reason', sa.String(length=300), nullable=True),
        sa.Column('out_time', sa.Time(), nullable=False),
        sa.Column('back_time', sa.Time(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('approver_id', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('out_at', sa.DateTime(), nullable=True),
        sa.Column('out_by', sa.Integer(), nullable=True),
        sa.Column('in_at', sa.DateTime(), nullable=True),
        sa.Column('in_by', sa.Integer(), nullable=True),
        sa.Column('minutes', sa.Integer(), nullable=True),
        sa.Column('over_allowance', sa.Boolean(), nullable=False),
        sa.Column('warned_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
        *_by('approver_id', 'out_by', 'in_by'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('gate_passes', 'id', 'employee_id', 'location_id', 'day', 'status')
    op.create_table(
        'visitors',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('phone', sa.String(length=20), nullable=True),
        sa.Column('company', sa.String(length=120), nullable=True),
        sa.Column('purpose', sa.String(length=200), nullable=True),
        sa.Column('host_id', sa.Integer(), nullable=True),
        sa.Column('people', sa.Integer(), nullable=False),
        sa.Column('id_kind', sa.String(length=20), nullable=True),
        sa.Column('id_last4', sa.String(length=4), nullable=True),
        sa.Column('vehicle', sa.String(length=20), nullable=True),
        sa.Column('photo_stored', sa.String(length=120), nullable=True),
        sa.Column('badge', sa.String(length=20), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('expected_on', sa.Date(), nullable=True),
        sa.Column('code_hash', sa.String(length=64), nullable=True),
        sa.Column('safety_ok', sa.Boolean(), nullable=False),
        sa.Column('host_note', sa.String(length=200), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.Column('in_at', sa.DateTime(), nullable=True),
        sa.Column('in_by', sa.Integer(), nullable=True),
        sa.Column('out_at', sa.DateTime(), nullable=True),
        sa.Column('out_by', sa.Integer(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('blanked_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='CASCADE'),
        *_by('host_id', 'decided_by', 'in_by', 'out_by', 'created_by'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('visitors', 'id', 'location_id', 'host_id', 'status', 'expected_on', 'code_hash', 'created_at')
    op.create_table(
        'material_passes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('number', sa.String(length=20), nullable=False),
        sa.Column('location_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=14), nullable=False),
        sa.Column('purpose', sa.String(length=300), nullable=False),
        sa.Column('party', sa.String(length=150), nullable=True),
        sa.Column('carrier', sa.String(length=100), nullable=True),
        sa.Column('vehicle', sa.String(length=20), nullable=True),
        sa.Column('expected_back', sa.Date(), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('requested_by', sa.Integer(), nullable=True),
        sa.Column('approver_id', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('out_at', sa.DateTime(), nullable=True),
        sa.Column('out_by', sa.Integer(), nullable=True),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.Column('warned_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='CASCADE'),
        *_by('requested_by', 'approver_id', 'out_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('number'),
    )
    _ix('material_passes', 'id', 'location_id', 'status', 'requested_by')
    op.create_table(
        'material_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('pass_id', sa.Integer(), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=False),
        sa.Column('qty', sa.Float(), nullable=False),
        sa.Column('unit', sa.String(length=12), nullable=False),
        sa.Column('asset_id', sa.Integer(), nullable=True),
        sa.Column('back_qty', sa.Float(), nullable=False),
        sa.Column('back_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['pass_id'], ['material_passes.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('material_items', 'id', 'pass_id')


def downgrade() -> None:
    op.drop_table('material_items')
    op.drop_table('material_passes')
    op.drop_table('visitors')
    op.drop_table('gate_passes')
    op.drop_constraint('fk_employees_gate_location', 'employees', type_='foreignkey')
    op.drop_column('employees', 'gate_location_id')
