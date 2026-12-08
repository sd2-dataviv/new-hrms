"""Roadmap 39: QA round 2 data repair (future salary structures back to scheduled; old policies published)
(2026-12-08)

Revision ID: e4a7c9d1f3b5
Revises: d9f1b3c5e7a2
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e4a7c9d1f3b5'
down_revision: Union[str, None] = 'd9f1b3c5e7a2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # BUG-01: a structure dated ahead was applied at once; where the record still has that pay, schedule it again
    op.execute("""
        UPDATE employees e SET monthly_salary = CAST(jc.before->>'monthly_salary' AS DOUBLE PRECISION)
        FROM job_changes jc
        WHERE jc.employee_id = e.id AND jc.source = 'structure' AND jc.status = 'applied'
          AND jc.effective_date > CURRENT_DATE
          AND jc.before->>'monthly_salary' IS NOT NULL
          AND ABS(e.monthly_salary - CAST(jc.after->>'monthly_salary' AS DOUBLE PRECISION)) < 0.005
    """)
    op.execute("""
        UPDATE job_changes jc SET status = 'approved', applied_at = NULL
        FROM employees e
        WHERE jc.employee_id = e.id AND jc.source = 'structure' AND jc.status = 'applied'
          AND jc.effective_date > CURRENT_DATE
          AND jc.before->>'monthly_salary' IS NOT NULL
          AND ABS(e.monthly_salary - CAST(jc.before->>'monthly_salary' AS DOUBLE PRECISION)) < 0.005
    """)
    # BUG-07: drafts are now hidden from staff; policies in use before publishing existed stay visible (version 1)
    op.execute("""
        UPDATE hr_policies SET version = 1, published_at = COALESCE(updated_at, created_at, NOW())
        WHERE is_active = TRUE AND published_at IS NULL
    """)


def downgrade() -> None:
    pass  # data repair: nothing to undo
