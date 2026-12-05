"""Roadmap 28 O: the company seal; bank account numbers, IBANs, ID numbers and pre-boarding answers sealed in the
database (2026-11-27)

The files on disk are encrypted by a separate one-off command (python -m app.services.filestore), not here.

Revision ID: 61a858652c4d
Revises: f9c762fafaee
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "61a858652c4d"
down_revision = "f9c762fafaee"
branch_labels = None
depends_on = None

FIELDS = (("employee_statutory", "bank_account", 20), ("employee_statutory", "iban", 34),
          ("payees", "bank_account", 35), ("employee_id_documents", "number", 60))


def _each(conn, table, col, fn):
    for rid, val in conn.execute(sa.text(f"SELECT id, {col} FROM {table} WHERE {col} IS NOT NULL")).fetchall():
        new = fn(val)
        if new != val:
            conn.execute(sa.text(f"UPDATE {table} SET {col} = :v WHERE id = :i"), {"v": new, "i": rid})


def _json(v):
    if v is None or isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return v


def upgrade():
    from app.core.fieldcrypt import seal_json, seal_str
    op.create_table(
        "company_seals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entity_id", sa.Integer, sa.ForeignKey("legal_entities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("source", sa.String(10), nullable=False, server_default="generated"),
        sa.Column("cert_pem", sa.Text, nullable=False),
        sa.Column("chain_pem", sa.Text, nullable=True),
        sa.Column("key_sealed", sa.Text, nullable=False),
        sa.Column("subject", sa.String(200), nullable=True),
        sa.Column("valid_to", sa.DateTime, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("uploaded_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_company_seals_entity_id", "company_seals", ["entity_id"])
    for table, col, n in FIELDS:
        with op.batch_alter_table(table) as b:
            b.alter_column(col, existing_type=sa.String(n), type_=sa.String(200))
    conn = op.get_bind()
    for table, col, _n in FIELDS:
        _each(conn, table, col, seal_str)
    for rid, data in conn.execute(sa.text("SELECT id, data FROM preboardings")).fetchall():
        d = _json(data)
        if isinstance(d, dict) and "_enc" not in d:
            conn.execute(sa.text("UPDATE preboardings SET data = CAST(:v AS JSON) WHERE id = :i"),
                         {"v": json.dumps(seal_json(d)), "i": rid})


def downgrade():
    from app.core.fieldcrypt import open_json, open_str
    conn = op.get_bind()
    for rid, data in conn.execute(sa.text("SELECT id, data FROM preboardings")).fetchall():
        d = _json(data)
        if isinstance(d, dict) and "_enc" in d:
            conn.execute(sa.text("UPDATE preboardings SET data = CAST(:v AS JSON) WHERE id = :i"),
                         {"v": json.dumps(open_json(d)), "i": rid})
    for table, col, _n in FIELDS:
        _each(conn, table, col, open_str)
    for table, col, n in FIELDS:
        with op.batch_alter_table(table) as b:
            b.alter_column(col, existing_type=sa.String(200), type_=sa.String(n))
    op.drop_index("ix_company_seals_entity_id", table_name="company_seals")
    op.drop_table("company_seals")
