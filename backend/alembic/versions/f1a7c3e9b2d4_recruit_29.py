"""Roadmap 29 B-F: hiring (requisitions, vacancies, applicants, Meera, interviews, channels) (2026-12-02)

Revision ID: f1a7c3e9b2d4
Revises: e8a5c1f2d6b3
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'f1a7c3e9b2d4'
down_revision: Union[str, None] = 'e8a5c1f2d6b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('job_templates',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=True),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('designation', sa.String(length=100), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('i18n', sa.JSON(), nullable=True),
    sa.Column('questions', sa.JSON(), nullable=False),
    sa.Column('skills', sa.JSON(), nullable=False),
    sa.Column('rounds', sa.JSON(), nullable=False),
    sa.Column('experience_min', sa.Float(), nullable=True),
    sa.Column('education', sa.String(length=200), nullable=True),
    sa.Column('grade_id', sa.Integer(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['grade_id'], ['pay_grades.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_job_templates_designation'), 'job_templates', ['designation'], unique=False)
    op.create_index(op.f('ix_job_templates_entity_id'), 'job_templates', ['entity_id'], unique=False)
    op.create_index(op.f('ix_job_templates_id'), 'job_templates', ['id'], unique=False)
    op.create_table('requisitions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('number', sa.String(length=20), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('department_id', sa.Integer(), nullable=True),
    sa.Column('designation', sa.String(length=100), nullable=False),
    sa.Column('headcount', sa.Integer(), nullable=False),
    sa.Column('grade_id', sa.Integer(), nullable=True),
    sa.Column('employment_type', sa.String(length=20), nullable=False),
    sa.Column('budget_monthly', sa.Float(), nullable=True),
    sa.Column('reason', sa.String(length=20), nullable=False),
    sa.Column('replacing_id', sa.Integer(), nullable=True),
    sa.Column('justification', sa.Text(), nullable=True),
    sa.Column('needed_by', sa.Date(), nullable=True),
    sa.Column('template_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('raised_by', sa.Integer(), nullable=True),
    sa.Column('approver_id', sa.Integer(), nullable=True),
    sa.Column('decided_by', sa.Integer(), nullable=True),
    sa.Column('decided_at', sa.DateTime(), nullable=True),
    sa.Column('decision_note', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['approver_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['decided_by'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['department_id'], ['departments.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['grade_id'], ['pay_grades.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['raised_by'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['replacing_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['template_id'], ['job_templates.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('number')
    )
    op.create_index(op.f('ix_requisitions_entity_id'), 'requisitions', ['entity_id'], unique=False)
    op.create_index(op.f('ix_requisitions_id'), 'requisitions', ['id'], unique=False)
    op.create_index(op.f('ix_requisitions_location_id'), 'requisitions', ['location_id'], unique=False)
    op.create_index(op.f('ix_requisitions_status'), 'requisitions', ['status'], unique=False)
    op.create_table('vacancies',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=20), nullable=False),
    sa.Column('requisition_id', sa.Integer(), nullable=True),
    sa.Column('template_id', sa.Integer(), nullable=True),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('department_id', sa.Integer(), nullable=True),
    sa.Column('designation', sa.String(length=100), nullable=False),
    sa.Column('title', sa.String(length=150), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('i18n', sa.JSON(), nullable=True),
    sa.Column('openings', sa.Integer(), nullable=False),
    sa.Column('employment_type', sa.String(length=20), nullable=False),
    sa.Column('shift_id', sa.Integer(), nullable=True),
    sa.Column('grade_id', sa.Integer(), nullable=True),
    sa.Column('pay_basis', sa.String(length=10), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('pay_min', sa.Float(), nullable=True),
    sa.Column('pay_target', sa.Float(), nullable=True),
    sa.Column('pay_max', sa.Float(), nullable=True),
    sa.Column('pay_disclosure', sa.String(length=8), nullable=False),
    sa.Column('notice_max_days', sa.Integer(), nullable=True),
    sa.Column('experience_min', sa.Float(), nullable=True),
    sa.Column('education', sa.String(length=200), nullable=True),
    sa.Column('questions', sa.JSON(), nullable=False),
    sa.Column('skills', sa.JSON(), nullable=False),
    sa.Column('rounds', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=8), nullable=False),
    sa.Column('is_public', sa.Boolean(), nullable=False),
    sa.Column('opens_on', sa.Date(), nullable=True),
    sa.Column('closes_on', sa.Date(), nullable=True),
    sa.Column('hiring_manager_id', sa.Integer(), nullable=True),
    sa.Column('recruiter_id', sa.Integer(), nullable=True),
    sa.Column('posting_budget', sa.JSON(), nullable=True),
    sa.Column('referral_bonus', sa.Float(), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['department_id'], ['departments.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['grade_id'], ['pay_grades.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['hiring_manager_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['recruiter_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requisition_id'], ['requisitions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['shift_id'], ['shifts.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['template_id'], ['job_templates.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_index(op.f('ix_vacancies_entity_id'), 'vacancies', ['entity_id'], unique=False)
    op.create_index(op.f('ix_vacancies_id'), 'vacancies', ['id'], unique=False)
    op.create_index(op.f('ix_vacancies_location_id'), 'vacancies', ['location_id'], unique=False)
    op.create_index(op.f('ix_vacancies_requisition_id'), 'vacancies', ['requisition_id'], unique=False)
    op.create_index(op.f('ix_vacancies_status'), 'vacancies', ['status'], unique=False)
    op.create_table('channel_posts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vacancy_id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('channel', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('external_id', sa.String(length=120), nullable=True),
    sa.Column('url', sa.String(length=500), nullable=True),
    sa.Column('cost', sa.Float(), nullable=True),
    sa.Column('currency', sa.String(length=3), nullable=True),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('meta', sa.JSON(), nullable=True),
    sa.Column('posted_by', sa.Integer(), nullable=True),
    sa.Column('posted_at', sa.DateTime(), nullable=True),
    sa.Column('closed_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['posted_by'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['vacancy_id'], ['vacancies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('vacancy_id', 'channel', name='uq_channel_post')
    )
    op.create_index(op.f('ix_channel_posts_entity_id'), 'channel_posts', ['entity_id'], unique=False)
    op.create_index(op.f('ix_channel_posts_id'), 'channel_posts', ['id'], unique=False)
    op.create_index(op.f('ix_channel_posts_vacancy_id'), 'channel_posts', ['vacancy_id'], unique=False)
    op.create_table('applicants',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('phone', sa.String(length=20), nullable=True),
    sa.Column('email', sa.String(length=120), nullable=True),
    sa.Column('phone_verified_at', sa.DateTime(), nullable=True),
    sa.Column('language', sa.String(length=5), nullable=False),
    sa.Column('city', sa.String(length=100), nullable=True),
    sa.Column('experience_years', sa.Float(), nullable=True),
    sa.Column('current_employer', sa.String(length=150), nullable=True),
    sa.Column('current_pay', sa.Float(), nullable=True),
    sa.Column('expected_pay', sa.Float(), nullable=True),
    sa.Column('notice_days', sa.Integer(), nullable=True),
    sa.Column('skills', sa.JSON(), nullable=False),
    sa.Column('education', sa.JSON(), nullable=False),
    sa.Column('employers', sa.JSON(), nullable=False),
    sa.Column('certifications', sa.JSON(), nullable=False),
    sa.Column('languages', sa.JSON(), nullable=False),
    sa.Column('resume_text', sa.Text(), nullable=True),
    sa.Column('parsed', sa.JSON(), nullable=True),
    sa.Column('parse_status', sa.String(length=10), nullable=False),
    sa.Column('parse_confidence', sa.Float(), nullable=True),
    sa.Column('embedding', sa.JSON(), nullable=True),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('source_detail', sa.String(length=150), nullable=True),
    sa.Column('agency_id', sa.Integer(), nullable=True),
    sa.Column('referrer_id', sa.Integer(), nullable=True),
    sa.Column('former_employee_id', sa.Integer(), nullable=True),
    sa.Column('consent_at', sa.DateTime(), nullable=True),
    sa.Column('consent_version', sa.String(length=20), nullable=True),
    sa.Column('pool_consent', sa.Boolean(), nullable=False),
    sa.Column('pool_consent_at', sa.DateTime(), nullable=True),
    sa.Column('last_activity_at', sa.DateTime(), nullable=False),
    sa.Column('delete_after', sa.Date(), nullable=True),
    sa.Column('deletion_notice_at', sa.DateTime(), nullable=True),
    sa.Column('erased_at', sa.DateTime(), nullable=True),
    sa.Column('tags', sa.JSON(), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['agency_id'], ['agencies.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['former_employee_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['referrer_id'], ['employees.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_applicants_delete_after'), 'applicants', ['delete_after'], unique=False)
    op.create_index(op.f('ix_applicants_email'), 'applicants', ['email'], unique=False)
    op.create_index(op.f('ix_applicants_entity_id'), 'applicants', ['entity_id'], unique=False)
    op.create_index(op.f('ix_applicants_id'), 'applicants', ['id'], unique=False)
    op.create_index(op.f('ix_applicants_phone'), 'applicants', ['phone'], unique=False)
    op.create_table('applicant_files',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('applicant_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('filename', sa.String(length=200), nullable=False),
    sa.Column('path', sa.String(length=400), nullable=False),
    sa.Column('mime', sa.String(length=100), nullable=True),
    sa.Column('size', sa.Integer(), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('uploaded_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_applicant_files_applicant_id'), 'applicant_files', ['applicant_id'], unique=False)
    op.create_index(op.f('ix_applicant_files_id'), 'applicant_files', ['id'], unique=False)
    op.create_table('meera_sessions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('token_sha256', sa.String(length=64), nullable=True),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('channel', sa.String(length=10), nullable=False),
    sa.Column('phone', sa.String(length=20), nullable=True),
    sa.Column('applicant_id', sa.Integer(), nullable=True),
    sa.Column('language', sa.String(length=5), nullable=False),
    sa.Column('state', sa.JSON(), nullable=False),
    sa.Column('otp_sha256', sa.String(length=64), nullable=True),
    sa.Column('otp_expires_at', sa.DateTime(), nullable=True),
    sa.Column('otp_fails', sa.Integer(), nullable=False),
    sa.Column('verified_at', sa.DateTime(), nullable=True),
    sa.Column('ip', sa.String(length=45), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('last_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_sha256')
    )
    op.create_index(op.f('ix_meera_sessions_entity_id'), 'meera_sessions', ['entity_id'], unique=False)
    op.create_index(op.f('ix_meera_sessions_id'), 'meera_sessions', ['id'], unique=False)
    op.create_index(op.f('ix_meera_sessions_phone'), 'meera_sessions', ['phone'], unique=False)
    op.create_table('applications',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('applicant_id', sa.Integer(), nullable=False),
    sa.Column('vacancy_id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('stage', sa.String(length=12), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('channel_post_id', sa.Integer(), nullable=True),
    sa.Column('answers', sa.JSON(), nullable=False),
    sa.Column('score', sa.Integer(), nullable=True),
    sa.Column('score_detail', sa.JSON(), nullable=True),
    sa.Column('screening', sa.String(length=10), nullable=False),
    sa.Column('knockout_failed', sa.String(length=60), nullable=True),
    sa.Column('hr_reason', sa.String(length=20), nullable=True),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('expected_pay', sa.Float(), nullable=True),
    sa.Column('owner_id', sa.Integer(), nullable=True),
    sa.Column('meera_active', sa.Boolean(), nullable=False),
    sa.Column('candidate_id', sa.Integer(), nullable=True),
    sa.Column('outcome_reason', sa.String(length=300), nullable=True),
    sa.Column('told_at', sa.DateTime(), nullable=True),
    sa.Column('applied_at', sa.DateTime(), nullable=False),
    sa.Column('stage_at', sa.DateTime(), nullable=False),
    sa.Column('last_message_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['candidate_id'], ['candidates.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['channel_post_id'], ['channel_posts.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['owner_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['vacancy_id'], ['vacancies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('applicant_id', 'vacancy_id', name='uq_application_person_vacancy')
    )
    op.create_index(op.f('ix_applications_applicant_id'), 'applications', ['applicant_id'], unique=False)
    op.create_index(op.f('ix_applications_entity_id'), 'applications', ['entity_id'], unique=False)
    op.create_index(op.f('ix_applications_id'), 'applications', ['id'], unique=False)
    op.create_index(op.f('ix_applications_stage'), 'applications', ['stage'], unique=False)
    op.create_index(op.f('ix_applications_vacancy_id'), 'applications', ['vacancy_id'], unique=False)
    op.create_table('recruit_messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('applicant_id', sa.Integer(), nullable=True),
    sa.Column('application_id', sa.Integer(), nullable=True),
    sa.Column('session_id', sa.Integer(), nullable=True),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('channel', sa.String(length=10), nullable=False),
    sa.Column('author', sa.String(length=10), nullable=False),
    sa.Column('hr_id', sa.Integer(), nullable=True),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('meta', sa.JSON(), nullable=True),
    sa.Column('read_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['hr_id'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['session_id'], ['meera_sessions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_recruit_messages_applicant_id'), 'recruit_messages', ['applicant_id'], unique=False)
    op.create_index(op.f('ix_recruit_messages_application_id'), 'recruit_messages', ['application_id'], unique=False)
    op.create_index(op.f('ix_recruit_messages_created_at'), 'recruit_messages', ['created_at'], unique=False)
    op.create_index(op.f('ix_recruit_messages_entity_id'), 'recruit_messages', ['entity_id'], unique=False)
    op.create_index(op.f('ix_recruit_messages_id'), 'recruit_messages', ['id'], unique=False)
    op.create_index(op.f('ix_recruit_messages_session_id'), 'recruit_messages', ['session_id'], unique=False)
    op.create_table('recruit_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('applicant_id', sa.Integer(), nullable=False),
    sa.Column('application_id', sa.Integer(), nullable=True),
    sa.Column('purpose', sa.String(length=10), nullable=False),
    sa.Column('token_sha256', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('used_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_sha256')
    )
    op.create_index(op.f('ix_recruit_links_applicant_id'), 'recruit_links', ['applicant_id'], unique=False)
    op.create_index(op.f('ix_recruit_links_id'), 'recruit_links', ['id'], unique=False)
    op.create_table('interview_slots',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vacancy_id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('round_no', sa.Integer(), nullable=False),
    sa.Column('starts_at', sa.DateTime(), nullable=False),
    sa.Column('minutes', sa.Integer(), nullable=False),
    sa.Column('capacity', sa.Integer(), nullable=False),
    sa.Column('booked', sa.Integer(), nullable=False),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('place', sa.String(length=300), nullable=True),
    sa.Column('interviewer_ids', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['vacancy_id'], ['vacancies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_interview_slots_entity_id'), 'interview_slots', ['entity_id'], unique=False)
    op.create_index(op.f('ix_interview_slots_id'), 'interview_slots', ['id'], unique=False)
    op.create_index(op.f('ix_interview_slots_starts_at'), 'interview_slots', ['starts_at'], unique=False)
    op.create_index(op.f('ix_interview_slots_vacancy_id'), 'interview_slots', ['vacancy_id'], unique=False)
    op.create_table('interviews',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('application_id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('slot_id', sa.Integer(), nullable=True),
    sa.Column('round_no', sa.Integer(), nullable=False),
    sa.Column('round_name', sa.String(length=100), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('starts_at', sa.DateTime(), nullable=False),
    sa.Column('minutes', sa.Integer(), nullable=False),
    sa.Column('place', sa.String(length=300), nullable=True),
    sa.Column('interviewer_ids', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('booked_by', sa.String(length=10), nullable=False),
    sa.Column('result', sa.String(length=6), nullable=True),
    sa.Column('reminders', sa.JSON(), nullable=False),
    sa.Column('reschedules', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['slot_id'], ['interview_slots.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_interviews_application_id'), 'interviews', ['application_id'], unique=False)
    op.create_index(op.f('ix_interviews_entity_id'), 'interviews', ['entity_id'], unique=False)
    op.create_index(op.f('ix_interviews_id'), 'interviews', ['id'], unique=False)
    op.create_index(op.f('ix_interviews_starts_at'), 'interviews', ['starts_at'], unique=False)
    op.create_index(op.f('ix_interviews_status'), 'interviews', ['status'], unique=False)
    op.create_table('scorecards',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('interview_id', sa.Integer(), nullable=False),
    sa.Column('interviewer_id', sa.Integer(), nullable=False),
    sa.Column('ratings', sa.JSON(), nullable=False),
    sa.Column('overall', sa.Integer(), nullable=True),
    sa.Column('recommendation', sa.String(length=10), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('submitted_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['interview_id'], ['interviews.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['interviewer_id'], ['employees.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('interview_id', 'interviewer_id', name='uq_scorecard_interviewer')
    )
    op.create_index(op.f('ix_scorecards_id'), 'scorecards', ['id'], unique=False)
    op.create_index(op.f('ix_scorecards_interview_id'), 'scorecards', ['interview_id'], unique=False)
    op.create_index(op.f('ix_scorecards_interviewer_id'), 'scorecards', ['interviewer_id'], unique=False)
    op.create_table('walkin_drives',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=150), nullable=False),
    sa.Column('vacancy_ids', sa.JSON(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('starts', sa.String(length=5), nullable=False),
    sa.Column('ends', sa.String(length=5), nullable=False),
    sa.Column('capacity', sa.Integer(), nullable=False),
    sa.Column('venue', sa.String(length=300), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['employees.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_walkin_drives_day'), 'walkin_drives', ['day'], unique=False)
    op.create_index(op.f('ix_walkin_drives_entity_id'), 'walkin_drives', ['entity_id'], unique=False)
    op.create_index(op.f('ix_walkin_drives_id'), 'walkin_drives', ['id'], unique=False)
    op.create_table('drive_tokens',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('drive_id', sa.Integer(), nullable=False),
    sa.Column('applicant_id', sa.Integer(), nullable=False),
    sa.Column('application_id', sa.Integer(), nullable=True),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('checked_in_at', sa.DateTime(), nullable=True),
    sa.Column('test_marks', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['drive_id'], ['walkin_drives.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code'),
    sa.UniqueConstraint('drive_id', 'number', name='uq_drive_token_number')
    )
    op.create_index(op.f('ix_drive_tokens_drive_id'), 'drive_tokens', ['drive_id'], unique=False)
    op.create_index(op.f('ix_drive_tokens_id'), 'drive_tokens', ['id'], unique=False)
    op.create_table('channel_accounts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('channel', sa.String(length=20), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('config', sa.JSON(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=True),
    sa.Column('last_error', sa.String(length=500), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('entity_id', 'channel', name='uq_channel_account')
    )
    op.create_index(op.f('ix_channel_accounts_entity_id'), 'channel_accounts', ['entity_id'], unique=False)
    op.create_index(op.f('ix_channel_accounts_id'), 'channel_accounts', ['id'], unique=False)
    op.create_table('referrals',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('vacancy_id', sa.Integer(), nullable=False),
    sa.Column('applicant_id', sa.Integer(), nullable=False),
    sa.Column('application_id', sa.Integer(), nullable=True),
    sa.Column('referrer_id', sa.Integer(), nullable=False),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('bonus_amount', sa.Float(), nullable=True),
    sa.Column('bonus_due_on', sa.Date(), nullable=True),
    sa.Column('pay_input_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['referrer_id'], ['employees.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['vacancy_id'], ['vacancies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_referrals_entity_id'), 'referrals', ['entity_id'], unique=False)
    op.create_index(op.f('ix_referrals_id'), 'referrals', ['id'], unique=False)
    op.create_index(op.f('ix_referrals_referrer_id'), 'referrals', ['referrer_id'], unique=False)
    op.create_index(op.f('ix_referrals_vacancy_id'), 'referrals', ['vacancy_id'], unique=False)
    op.create_table('inbound_mails',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=True),
    sa.Column('message_id', sa.String(length=300), nullable=False),
    sa.Column('sender', sa.String(length=200), nullable=True),
    sa.Column('subject', sa.String(length=300), nullable=True),
    sa.Column('vacancy_id', sa.Integer(), nullable=True),
    sa.Column('applicant_id', sa.Integer(), nullable=True),
    sa.Column('channel', sa.String(length=20), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('received_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['applicant_id'], ['applicants.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entity_id'], ['legal_entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['vacancy_id'], ['vacancies.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('message_id')
    )
    op.create_index(op.f('ix_inbound_mails_entity_id'), 'inbound_mails', ['entity_id'], unique=False)
    op.create_index(op.f('ix_inbound_mails_id'), 'inbound_mails', ['id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_inbound_mails_id'), table_name='inbound_mails')
    op.drop_index(op.f('ix_inbound_mails_entity_id'), table_name='inbound_mails')
    op.drop_table('inbound_mails')
    op.drop_index(op.f('ix_referrals_vacancy_id'), table_name='referrals')
    op.drop_index(op.f('ix_referrals_referrer_id'), table_name='referrals')
    op.drop_index(op.f('ix_referrals_id'), table_name='referrals')
    op.drop_index(op.f('ix_referrals_entity_id'), table_name='referrals')
    op.drop_table('referrals')
    op.drop_index(op.f('ix_channel_accounts_id'), table_name='channel_accounts')
    op.drop_index(op.f('ix_channel_accounts_entity_id'), table_name='channel_accounts')
    op.drop_table('channel_accounts')
    op.drop_index(op.f('ix_drive_tokens_id'), table_name='drive_tokens')
    op.drop_index(op.f('ix_drive_tokens_drive_id'), table_name='drive_tokens')
    op.drop_table('drive_tokens')
    op.drop_index(op.f('ix_walkin_drives_id'), table_name='walkin_drives')
    op.drop_index(op.f('ix_walkin_drives_entity_id'), table_name='walkin_drives')
    op.drop_index(op.f('ix_walkin_drives_day'), table_name='walkin_drives')
    op.drop_table('walkin_drives')
    op.drop_index(op.f('ix_scorecards_interviewer_id'), table_name='scorecards')
    op.drop_index(op.f('ix_scorecards_interview_id'), table_name='scorecards')
    op.drop_index(op.f('ix_scorecards_id'), table_name='scorecards')
    op.drop_table('scorecards')
    op.drop_index(op.f('ix_interviews_status'), table_name='interviews')
    op.drop_index(op.f('ix_interviews_starts_at'), table_name='interviews')
    op.drop_index(op.f('ix_interviews_id'), table_name='interviews')
    op.drop_index(op.f('ix_interviews_entity_id'), table_name='interviews')
    op.drop_index(op.f('ix_interviews_application_id'), table_name='interviews')
    op.drop_table('interviews')
    op.drop_index(op.f('ix_interview_slots_vacancy_id'), table_name='interview_slots')
    op.drop_index(op.f('ix_interview_slots_starts_at'), table_name='interview_slots')
    op.drop_index(op.f('ix_interview_slots_id'), table_name='interview_slots')
    op.drop_index(op.f('ix_interview_slots_entity_id'), table_name='interview_slots')
    op.drop_table('interview_slots')
    op.drop_index(op.f('ix_recruit_links_id'), table_name='recruit_links')
    op.drop_index(op.f('ix_recruit_links_applicant_id'), table_name='recruit_links')
    op.drop_table('recruit_links')
    op.drop_index(op.f('ix_recruit_messages_session_id'), table_name='recruit_messages')
    op.drop_index(op.f('ix_recruit_messages_id'), table_name='recruit_messages')
    op.drop_index(op.f('ix_recruit_messages_entity_id'), table_name='recruit_messages')
    op.drop_index(op.f('ix_recruit_messages_created_at'), table_name='recruit_messages')
    op.drop_index(op.f('ix_recruit_messages_application_id'), table_name='recruit_messages')
    op.drop_index(op.f('ix_recruit_messages_applicant_id'), table_name='recruit_messages')
    op.drop_table('recruit_messages')
    op.drop_index(op.f('ix_applications_vacancy_id'), table_name='applications')
    op.drop_index(op.f('ix_applications_stage'), table_name='applications')
    op.drop_index(op.f('ix_applications_id'), table_name='applications')
    op.drop_index(op.f('ix_applications_entity_id'), table_name='applications')
    op.drop_index(op.f('ix_applications_applicant_id'), table_name='applications')
    op.drop_table('applications')
    op.drop_index(op.f('ix_meera_sessions_phone'), table_name='meera_sessions')
    op.drop_index(op.f('ix_meera_sessions_id'), table_name='meera_sessions')
    op.drop_index(op.f('ix_meera_sessions_entity_id'), table_name='meera_sessions')
    op.drop_table('meera_sessions')
    op.drop_index(op.f('ix_applicant_files_id'), table_name='applicant_files')
    op.drop_index(op.f('ix_applicant_files_applicant_id'), table_name='applicant_files')
    op.drop_table('applicant_files')
    op.drop_index(op.f('ix_applicants_phone'), table_name='applicants')
    op.drop_index(op.f('ix_applicants_id'), table_name='applicants')
    op.drop_index(op.f('ix_applicants_entity_id'), table_name='applicants')
    op.drop_index(op.f('ix_applicants_email'), table_name='applicants')
    op.drop_index(op.f('ix_applicants_delete_after'), table_name='applicants')
    op.drop_table('applicants')
    op.drop_index(op.f('ix_channel_posts_vacancy_id'), table_name='channel_posts')
    op.drop_index(op.f('ix_channel_posts_id'), table_name='channel_posts')
    op.drop_index(op.f('ix_channel_posts_entity_id'), table_name='channel_posts')
    op.drop_table('channel_posts')
    op.drop_index(op.f('ix_vacancies_status'), table_name='vacancies')
    op.drop_index(op.f('ix_vacancies_requisition_id'), table_name='vacancies')
    op.drop_index(op.f('ix_vacancies_location_id'), table_name='vacancies')
    op.drop_index(op.f('ix_vacancies_id'), table_name='vacancies')
    op.drop_index(op.f('ix_vacancies_entity_id'), table_name='vacancies')
    op.drop_table('vacancies')
    op.drop_index(op.f('ix_requisitions_status'), table_name='requisitions')
    op.drop_index(op.f('ix_requisitions_location_id'), table_name='requisitions')
    op.drop_index(op.f('ix_requisitions_id'), table_name='requisitions')
    op.drop_index(op.f('ix_requisitions_entity_id'), table_name='requisitions')
    op.drop_table('requisitions')
    op.drop_index(op.f('ix_job_templates_id'), table_name='job_templates')
    op.drop_index(op.f('ix_job_templates_entity_id'), table_name='job_templates')
    op.drop_index(op.f('ix_job_templates_designation'), table_name='job_templates')
    op.drop_table('job_templates')
