"""Phase 14 F: profile change requests; employees.address / emergency_contact / directory_show_phone
(filled once from the pre-boarding of people already hired); employee_statutory.bank_changed_at

Revision ID: f1a3c5e7b9d2
Revises: e9b1d3f5a7c8
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "f1a3c5e7b9d2"
down_revision = "e9b1d3f5a7c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("address", sa.JSON(), nullable=True))
    op.add_column("employees", sa.Column("emergency_contact", sa.JSON(), nullable=True))
    op.add_column("employees", sa.Column("directory_show_phone", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("employee_statutory", sa.Column("bank_changed_at", sa.DateTime(), nullable=True))
    op.create_table(
        "profile_change_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("group", sa.String(12), nullable=False),
        sa.Column("new_values", sa.JSON(), nullable=False),
        sa.Column("old_values", sa.JSON(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("proof_stored", sa.String(120), nullable=True),
        sa.Column("proof_name", sa.String(120), nullable=True),
        sa.Column("proof_type", sa.String(40), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("reject_reason", sa.String(300), nullable=True),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_profile_change_requests_employee_id", "profile_change_requests", ["employee_id"])
    op.create_index("ix_profile_change_requests_status", "profile_change_requests", ["status"])

    # People hired through pre-boarding: their address and emergency contact, once
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT c.employee_id, p.data FROM preboardings p JOIN candidates c ON c.id = p.candidate_id "
        "WHERE c.employee_id IS NOT NULL")).fetchall()
    for emp_id, data in rows:
        d = data if isinstance(data, dict) else json.loads(data or "{}")
        per = (d or {}).get("personal") or {}
        addr = {k: per.get(s) for k, s in (("line", "address"), ("city", "city"), ("state", "state"), ("pin", "postal_code"))
                if per.get(s)}
        em = {k: per.get(s) for k, s in (("name", "emergency_name"), ("relation", "emergency_relation"),
                                         ("phone", "emergency_phone")) if per.get(s)}
        if addr or em:
            bind.execute(sa.text("UPDATE employees SET address = COALESCE(address, CAST(:a AS JSON)), "
                                 "emergency_contact = COALESCE(emergency_contact, CAST(:e AS JSON)) WHERE id = :i"),
                         {"a": json.dumps(addr) if addr else None, "e": json.dumps(em) if em else None, "i": emp_id})


def downgrade() -> None:
    op.drop_table("profile_change_requests")
    op.drop_column("employee_statutory", "bank_changed_at")
    op.drop_column("employees", "directory_show_phone")
    op.drop_column("employees", "emergency_contact")
    op.drop_column("employees", "address")
