"""Roadmap 34 J: learning (LMS): courses, items, rules, assignments, quiz attempts, classroom sessions (2026-12-04)

Revision ID: f3a8c2e6b1d9
Revises: e1c4a7d9f2b6
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f3a8c2e6b1d9'
down_revision: Union[str, None] = 'e1c4a7d9f2b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _ix(table, *cols):
    for c in cols:
        op.create_index(op.f(f'ix_{table}_{c}'), table, [c], unique=False)


def _by(*cols):
    return [sa.ForeignKeyConstraint([c], ['employees.id'], ondelete='SET NULL') for c in cols]


def upgrade() -> None:
    op.create_table(
        'courses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=160), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('category', sa.String(length=20), nullable=False),
        sa.Column('est_minutes', sa.Integer(), nullable=True),
        sa.Column('pass_mark', sa.Integer(), nullable=False),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.Column('validity_months', sa.Integer(), nullable=True),
        sa.Column('skill_id', sa.Integer(), nullable=True),
        sa.Column('skill_level', sa.Integer(), nullable=True),
        sa.Column('required_before_work', sa.Boolean(), nullable=False),
        sa.Column('tr', sa.JSON(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['skill_id'], ['skills.id'], ondelete='SET NULL'),
        *_by('created_by'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('courses', 'id', 'category')
    op.create_table(
        'course_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('course_id', sa.Integer(), nullable=False),
        sa.Column('sort', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=True),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('url', sa.String(length=500), nullable=True),
        sa.Column('file_stored', sa.String(length=120), nullable=True),
        sa.Column('file_name', sa.String(length=160), nullable=True),
        sa.Column('file_type', sa.String(length=60), nullable=True),
        sa.Column('file_size', sa.Integer(), nullable=True),
        sa.Column('q_kind', sa.String(length=10), nullable=True),
        sa.Column('options', sa.JSON(), nullable=True),
        sa.Column('answer', sa.JSON(), nullable=True),
        sa.Column('tr', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('course_items', 'id', 'course_id')
    op.create_table(
        'course_rules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('course_id', sa.Integer(), nullable=False),
        sa.Column('entity_ids', sa.JSON(), nullable=False),
        sa.Column('location_ids', sa.JSON(), nullable=False),
        sa.Column('department_ids', sa.JSON(), nullable=False),
        sa.Column('designations', sa.JSON(), nullable=False),
        sa.Column('worker_types', sa.JSON(), nullable=False),
        sa.Column('who', sa.String(length=12), nullable=False),
        sa.Column('due_days', sa.Integer(), nullable=False),
        sa.Column('starts_on', sa.Date(), nullable=False),
        sa.Column('repeat', sa.Boolean(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ondelete='CASCADE'),
        *_by('created_by'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('course_rules', 'id', 'course_id')
    op.create_table(
        'training_sessions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('course_id', sa.Integer(), nullable=False),
        sa.Column('trainer_id', sa.Integer(), nullable=True),
        sa.Column('trainer_name', sa.String(length=120), nullable=True),
        sa.Column('location_id', sa.Integer(), nullable=True),
        sa.Column('venue', sa.String(length=160), nullable=True),
        sa.Column('starts_at', sa.DateTime(), nullable=False),
        sa.Column('minutes', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('notes', sa.String(length=500), nullable=True),
        sa.Column('marked_by', sa.Integer(), nullable=True),
        sa.Column('marked_at', sa.DateTime(), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
        *_by('trainer_id', 'marked_by', 'created_by'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('training_sessions', 'id', 'course_id', 'location_id', 'starts_at')
    op.create_table(
        'course_assignments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('course_id', sa.Integer(), nullable=False),
        sa.Column('due_on', sa.Date(), nullable=True),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('rule_id', sa.Integer(), nullable=True),
        sa.Column('assigned_by', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('seen', sa.JSON(), nullable=False),
        sa.Column('score', sa.Integer(), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('extra_attempts', sa.Integer(), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('valid_until', sa.Date(), nullable=True),
        sa.Column('certificate_no', sa.String(length=30), nullable=True),
        sa.Column('session_id', sa.Integer(), nullable=True),
        sa.Column('renewal_of_id', sa.Integer(), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['rule_id'], ['course_rules.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['session_id'], ['training_sessions.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['renewal_of_id'], ['course_assignments.id'], ondelete='SET NULL'),
        *_by('assigned_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('certificate_no'),
    )
    _ix('course_assignments', 'id', 'employee_id', 'course_id', 'due_on', 'status', 'valid_until')
    op.create_table(
        'quiz_attempts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('assignment_id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('answers', sa.JSON(), nullable=False),
        sa.Column('score', sa.Integer(), nullable=False),
        sa.Column('passed', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['assignment_id'], ['course_assignments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    _ix('quiz_attempts', 'id', 'assignment_id', 'employee_id')
    op.create_table(
        'session_attendees',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('session_id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('present', sa.Boolean(), nullable=True),
        sa.Column('score', sa.Integer(), nullable=True),
        sa.Column('assignment_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['session_id'], ['training_sessions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['assignment_id'], ['course_assignments.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('session_id', 'employee_id', name='uq_session_attendee'),
    )
    _ix('session_attendees', 'id', 'session_id', 'employee_id')


def downgrade() -> None:
    for t in ('session_attendees', 'quiz_attempts', 'course_assignments', 'training_sessions', 'course_rules',
              'course_items', 'courses'):
        op.drop_table(t)
