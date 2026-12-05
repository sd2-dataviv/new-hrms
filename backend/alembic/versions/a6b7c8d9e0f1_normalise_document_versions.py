"""normalise legacy document versions

Documents generated before the lifecycle existed were all backfilled to
version 1 / published by f5a6b7c8d9e0. Where an employee had several documents
of the same type, that left every one of them looking current — so an employee
could download nine "current" offer letters.

This renumbers each (employee, type) group by creation order and archives all
but the newest live one. Revoked documents keep their state: revocation is a
deliberate decision that must not be undone by a housekeeping migration.

Revision ID: a6b7c8d9e0f1
Revises: f5a6b7c8d9e0
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a6b7c8d9e0f1'
down_revision: Union[str, None] = 'f5a6b7c8d9e0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1) Sequential version numbers per (employee, document_type), oldest first.
    op.execute("""
        WITH ordered AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY employee_id, document_type
                       ORDER BY created_at, id
                   ) AS seq
            FROM documents
        )
        UPDATE documents d
        SET version = o.seq
        FROM ordered o
        WHERE d.id = o.id
    """)

    # 2) Point each row at its predecessor so the chain is navigable.
    op.execute("""
        WITH chain AS (
            SELECT id,
                   LAG(id) OVER (
                       PARTITION BY employee_id, document_type
                       ORDER BY version
                   ) AS prev_id
            FROM documents
        )
        UPDATE documents d
        SET supersedes = c.prev_id
        FROM chain c
        WHERE d.id = c.id AND d.supersedes IS NULL
    """)

    # 3) Archive every live row that is not the newest of its group. Revoked
    #    rows are excluded from both the ranking and the update.
    op.execute("""
        WITH ranked AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY employee_id, document_type
                       ORDER BY version DESC
                   ) AS rank
            FROM documents
            WHERE status IN ('draft', 'published')
        )
        UPDATE documents d
        SET status = 'archived'
        FROM ranked r
        WHERE d.id = r.id AND r.rank > 1
    """)


def downgrade() -> None:
    # Renumbering is not reversible — the original (uniformly 1) values carried
    # no information to restore.
    pass
