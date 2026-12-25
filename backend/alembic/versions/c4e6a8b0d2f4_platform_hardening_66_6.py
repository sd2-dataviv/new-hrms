"""§66 phase 6: platform hardening (the ID numbers and the company account sealed, keyed account hashes, the audit
log append-only, webhook dead letters, SAML and SCIM groups, HR scope by department and site)
(2026-12-25)

Revision ID: c4e6a8b0d2f4
Revises: d6f8b0c2e4a7
"""
import hashlib
import json
import secrets
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c4e6a8b0d2f4'
down_revision: Union[str, None] = 'd6f8b0c2e4a7'   # after §73 (merge into main)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (table, column, old length, normalise): sealed with the deterministic seal, so an exact match still works
SEALED = (("employee_statutory", "uan", 12, "digits"), ("employee_statutory", "pf_number", 30, "upper"),
          ("employee_statutory", "esic_ip", 10, "digits"), ("employee_statutory", "pan", 10, "upper"),
          ("employee_statutory", "wps_person_id", 20, "upper"), ("payees", "pan", 10, "upper"),
          ("company_bank_accounts", "account_number", 35, "plain"),
          ("company_bank_accounts", "rzp_account_number", 40, "plain"))

APPEND_ONLY = """
CREATE OR REPLACE FUNCTION hrms_audit_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' AND TG_TABLE_NAME = 'audit_logs' AND current_setting('hrms.audit_trim', true) = 'on' THEN
    RETURN OLD;
  END IF;
  RAISE EXCEPTION USING ERRCODE = 'insufficient_privilege',
    MESSAGE = 'The audit log is append-only: ' || TG_OP || ' on ' || TG_TABLE_NAME || ' is refused';
END $$;
CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs
  FOR EACH ROW EXECUTE FUNCTION hrms_audit_append_only();
CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs
  FOR EACH STATEMENT EXECUTE FUNCTION hrms_audit_append_only();
CREATE TRIGGER audit_digests_append_only BEFORE UPDATE OR DELETE ON audit_digests
  FOR EACH ROW EXECUTE FUNCTION hrms_audit_append_only();
CREATE TRIGGER audit_digests_no_truncate BEFORE TRUNCATE ON audit_digests
  FOR EACH STATEMENT EXECUTE FUNCTION hrms_audit_append_only();
CREATE OR REPLACE FUNCTION hrms_audit_trim(before timestamp without time zone, keep text[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE n integer;
BEGIN
  IF before > (now() AT TIME ZONE 'UTC') - interval '7 years' + interval '1 day' THEN
    RAISE EXCEPTION 'Audit rows are kept for at least 7 years' USING ERRCODE = 'insufficient_privilege';
  END IF;
  PERFORM set_config('hrms.audit_trim', 'on', true);
  DELETE FROM audit_logs WHERE "timestamp" < before
    AND NOT COALESCE(resource_type = 'employee' AND resource_id = ANY(COALESCE(keep, ARRAY[]::text[])), false);
  GET DIAGNOSTICS n = ROW_COUNT;
  PERFORM set_config('hrms.audit_trim', 'off', true);
  RETURN n;
END $$;
REVOKE ALL ON FUNCTION hrms_audit_trim(timestamp without time zone, text[]) FROM PUBLIC;
"""
DROP_APPEND_ONLY = """
DROP TRIGGER IF EXISTS audit_logs_append_only ON audit_logs;
DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs;
DROP TRIGGER IF EXISTS audit_digests_append_only ON audit_digests;
DROP TRIGGER IF EXISTS audit_digests_no_truncate ON audit_digests;
DROP FUNCTION IF EXISTS hrms_audit_trim(timestamp without time zone, text[]);
DROP FUNCTION IF EXISTS hrms_audit_append_only();
"""


def _norm(v, how):
    v = "".join(str(v).split())
    return v.upper() if how in ("upper", "digits") else v


def _rows(conn, table, col):
    return conn.execute(sa.text(f"SELECT id, {col} FROM {table} WHERE {col} IS NOT NULL")).fetchall()


def _json(v):
    if v is None or isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return v


def _plain_hash(account, ifsc):
    return hashlib.sha256(f"{account.strip()}|{(ifsc or '').strip().upper()}".encode()).hexdigest()


def _keyed_hash(account, ifsc):
    from app.core.fieldcrypt import lookup_hash
    return lookup_hash(f"{account.strip()}|{(ifsc or '').strip().upper()}")


def _rehash(conn, old, new, forget):
    """The account hashes from the `old` scheme to the `new` one; a hash that matches the current account under
    neither is an account changed since: bank_hash cleared (a new fund account), a payout line's made unmatchable."""
    from app.core.fieldcrypt import open_str
    banks = {}
    for table, key in (("employee_statutory", "employee_id"), ("payees", "id")):
        for rid, owner, acct, ifsc, h in conn.execute(sa.text(
                f"SELECT id, {key}, bank_account, bank_ifsc, bank_hash FROM {table}")).fetchall():
            acct = open_str(acct)
            banks[(table, owner)] = (acct, ifsc)
            if not h:
                continue
            if acct and old(acct, ifsc) == h:
                conn.execute(sa.text(f"UPDATE {table} SET bank_hash = :h WHERE id = :i"), {"h": new(acct, ifsc), "i": rid})
            elif forget:
                conn.execute(sa.text(f"UPDATE {table} SET bank_hash = NULL, rzp_fund_account_id = NULL WHERE id = :i"),
                             {"i": rid})
    for rid, emp, payee, h in conn.execute(sa.text(
            "SELECT id, employee_id, payee_id, account_hash FROM payout_lines WHERE account_hash IS NOT NULL")).fetchall():
        acct, ifsc = banks.get(("payees", payee) if payee else ("employee_statutory", emp), (None, None))
        if acct and old(acct, ifsc) == h:
            conn.execute(sa.text("UPDATE payout_lines SET account_hash = :h WHERE id = :i"),
                         {"h": new(acct, ifsc), "i": rid})
        elif forget:
            conn.execute(sa.text("UPDATE payout_lines SET account_hash = :h WHERE id = :i"),
                         {"h": secrets.token_hex(32), "i": rid})


def upgrade() -> None:
    from app.core.fieldcrypt import seal_json, seal_str
    conn = op.get_bind()
    pg = conn.dialect.name == "postgresql"

    # A. the ID numbers and the company account sealed; the account hashes keyed
    for table, col, n, _how in SEALED:
        with op.batch_alter_table(table) as b:
            b.alter_column(col, existing_type=sa.String(n), type_=sa.String(200))
    for table, col, _n, how in SEALED:
        for rid, val in _rows(conn, table, col):
            if not str(val).startswith("enc1:"):
                v = _norm(val, how)
                conn.execute(sa.text(f"UPDATE {table} SET {col} = :v WHERE id = :i"),
                             {"v": seal_str(v) if v else None, "i": rid})
    for rid, data in conn.execute(sa.text("SELECT id, rent FROM tax_declarations WHERE rent IS NOT NULL")).fetchall():
        d = _json(data)
        if isinstance(d, dict) and "_enc" not in d:
            conn.execute(sa.text("UPDATE tax_declarations SET rent = CAST(:v AS JSON) WHERE id = :i"),
                         {"v": json.dumps(seal_json(d)), "i": rid})
    _rehash(conn, _plain_hash, _keyed_hash, forget=True)

    # C. the audit log: append-only at the database (PostgreSQL)
    if pg:
        op.execute(APPEND_ONLY)

    # E. webhook deliveries kept until delivered, then dead letters
    op.add_column('webhook_deliveries', sa.Column('state', sa.String(10), nullable=False, server_default='queued'))
    op.add_column('webhook_deliveries', sa.Column('next_try_at', sa.DateTime(), nullable=True))
    op.add_column('webhook_deliveries', sa.Column('dead_at', sa.DateTime(), nullable=True))
    op.add_column('webhook_deliveries', sa.Column('discarded_by', sa.Integer(),
                                                  sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True))
    op.add_column('webhook_deliveries', sa.Column('discard_reason', sa.String(300), nullable=True))
    op.add_column('webhook_deliveries', sa.Column('replay_of', sa.Integer(),
                                                  sa.ForeignKey('webhook_deliveries.id', ondelete='SET NULL'),
                                                  nullable=True))
    op.create_index('ix_webhook_deliveries_state', 'webhook_deliveries', ['state'])
    op.create_index('ix_webhook_deliveries_next_try_at', 'webhook_deliveries', ['next_try_at'])
    conn.execute(sa.text("UPDATE webhook_deliveries SET state = CASE WHEN ok THEN 'delivered' "
                         "WHEN ok IS NULL THEN 'queued' ELSE 'dead' END"))
    conn.execute(sa.text("UPDATE webhook_deliveries SET next_try_at = created_at WHERE state = 'queued'"))
    conn.execute(sa.text("UPDATE webhook_deliveries SET dead_at = created_at WHERE state = 'dead'"))

    # F. SAML and SCIM groups
    op.add_column('sso_providers', sa.Column('protocol', sa.String(5), nullable=False, server_default='oidc'))
    with op.batch_alter_table('sso_providers') as b:
        b.alter_column('issuer', existing_type=sa.String(300), nullable=True)
        b.alter_column('client_id', existing_type=sa.String(300), nullable=True)
    op.add_column('sso_providers', sa.Column('saml_entity_id', sa.String(300), nullable=True))
    op.add_column('sso_providers', sa.Column('saml_sso_url', sa.String(500), nullable=True))
    op.add_column('sso_providers', sa.Column('saml_certs', sa.JSON(), nullable=True))
    op.add_column('sso_providers', sa.Column('saml_metadata_url', sa.String(500), nullable=True))
    op.add_column('sso_login_states', sa.Column('saml_result', sa.JSON(), nullable=True))
    op.create_table(
        'saml_assertions_seen',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('provider_id', sa.Integer(), sa.ForeignKey('sso_providers.id', ondelete='CASCADE'), nullable=False),
        sa.Column('assertion_id', sa.String(200), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('provider_id', 'assertion_id', name='uq_saml_assertion_seen'),
    )
    op.create_index('ix_saml_assertions_seen_id', 'saml_assertions_seen', ['id'])
    op.create_index('ix_saml_assertions_seen_expires_at', 'saml_assertions_seen', ['expires_at'])
    op.create_table(
        'scim_groups',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('display_name', sa.String(200), nullable=False, unique=True),
        sa.Column('external_id', sa.String(255), nullable=True),
        sa.Column('api_key_id', sa.Integer(), sa.ForeignKey('api_keys.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_scim_groups_id', 'scim_groups', ['id'])
    op.create_index('ix_scim_groups_external_id', 'scim_groups', ['external_id'])
    op.create_table(
        'scim_group_members',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('scim_groups.id', ondelete='CASCADE'), nullable=False),
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('employees.id', ondelete='CASCADE'), nullable=False),
        sa.UniqueConstraint('group_id', 'employee_id', name='uq_scim_group_member'),
    )
    op.create_index('ix_scim_group_members_id', 'scim_group_members', ['id'])
    op.create_index('ix_scim_group_members_group_id', 'scim_group_members', ['group_id'])
    op.create_index('ix_scim_group_members_employee_id', 'scim_group_members', ['employee_id'])
    op.create_table(
        'scim_group_roles',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('scim_groups.id', ondelete='CASCADE'), nullable=False,
                  unique=True),
        sa.Column('hr_role', sa.String(12), nullable=True),
        sa.Column('hr_access_role_id', sa.Integer(), sa.ForeignKey('hr_access_roles.id', ondelete='CASCADE'),
                  nullable=True),
        sa.Column('scopes', sa.JSON(), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False, server_default='100'),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('employees.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_scim_group_roles_id', 'scim_group_roles', ['id'])
    op.add_column('employees', sa.Column('role_source', sa.String(6), nullable=False, server_default='manual'))

    # G. HR scope by department and site
    op.add_column('hr_scopes', sa.Column('department_id', sa.Integer(),
                                         sa.ForeignKey('departments.id', ondelete='RESTRICT'), nullable=True))
    op.add_column('hr_scopes', sa.Column('location_id', sa.Integer(),
                                         sa.ForeignKey('locations.id', ondelete='RESTRICT'), nullable=True))
    with op.batch_alter_table('hr_scopes') as b:
        b.drop_constraint('uq_hr_scope', type_='unique')
        b.create_unique_constraint('uq_hr_scope', ['employee_id', 'entity_id', 'division_id', 'department_id',
                                                   'location_id'])


def downgrade() -> None:
    from app.core.fieldcrypt import open_json, open_str
    conn = op.get_bind()
    narrow = conn.execute(sa.text("SELECT count(*) FROM hr_scopes WHERE department_id IS NOT NULL "
                                  "OR location_id IS NOT NULL")).scalar()
    if narrow:                       # dropping them would widen those HR users' access without anyone noticing
        raise RuntimeError(f"{narrow} HR scope rows use a department or site: change them (Organisation -> HR "
                           "Access) before going back")
    with op.batch_alter_table('hr_scopes') as b:
        b.drop_constraint('uq_hr_scope', type_='unique')
    with op.batch_alter_table('hr_scopes') as b:
        b.drop_column('location_id')
        b.drop_column('department_id')
        b.create_unique_constraint('uq_hr_scope', ['employee_id', 'entity_id', 'division_id'])
    op.drop_column('employees', 'role_source')
    op.drop_index('ix_scim_group_roles_id', table_name='scim_group_roles')
    op.drop_table('scim_group_roles')
    for ix in ('ix_scim_group_members_employee_id', 'ix_scim_group_members_group_id', 'ix_scim_group_members_id'):
        op.drop_index(ix, table_name='scim_group_members')
    op.drop_table('scim_group_members')
    op.drop_index('ix_scim_groups_external_id', table_name='scim_groups')
    op.drop_index('ix_scim_groups_id', table_name='scim_groups')
    op.drop_table('scim_groups')
    op.drop_index('ix_saml_assertions_seen_expires_at', table_name='saml_assertions_seen')
    op.drop_index('ix_saml_assertions_seen_id', table_name='saml_assertions_seen')
    op.drop_table('saml_assertions_seen')
    op.drop_column('sso_login_states', 'saml_result')
    conn.execute(sa.text("DELETE FROM sso_login_states WHERE provider_id IN (SELECT id FROM sso_providers "
                         "WHERE protocol = 'saml')"))
    conn.execute(sa.text("DELETE FROM sso_identities WHERE provider_id IN (SELECT id FROM sso_providers "
                         "WHERE protocol = 'saml')"))
    conn.execute(sa.text("DELETE FROM sso_providers WHERE protocol = 'saml'"))
    for col in ('saml_metadata_url', 'saml_certs', 'saml_sso_url', 'saml_entity_id', 'protocol'):
        op.drop_column('sso_providers', col)
    with op.batch_alter_table('sso_providers') as b:
        b.alter_column('issuer', existing_type=sa.String(300), nullable=False)
        b.alter_column('client_id', existing_type=sa.String(300), nullable=False)
    op.drop_index('ix_webhook_deliveries_next_try_at', table_name='webhook_deliveries')
    op.drop_index('ix_webhook_deliveries_state', table_name='webhook_deliveries')
    with op.batch_alter_table('webhook_deliveries') as b:
        for col in ('replay_of', 'discard_reason', 'discarded_by', 'dead_at', 'next_try_at', 'state'):
            b.drop_column(col)
    if conn.dialect.name == "postgresql":
        op.execute(DROP_APPEND_ONLY)
    _rehash(conn, _keyed_hash, _plain_hash, forget=False)
    for rid, data in conn.execute(sa.text("SELECT id, rent FROM tax_declarations WHERE rent IS NOT NULL")).fetchall():
        d = _json(data)
        if isinstance(d, dict) and "_enc" in d:
            conn.execute(sa.text("UPDATE tax_declarations SET rent = CAST(:v AS JSON) WHERE id = :i"),
                         {"v": json.dumps(open_json(d)), "i": rid})
    for table, col, _n, _how in SEALED:
        for rid, val in _rows(conn, table, col):
            if str(val).startswith("enc1:"):
                conn.execute(sa.text(f"UPDATE {table} SET {col} = :v WHERE id = :i"), {"v": open_str(val), "i": rid})
    for table, col, n, _how in SEALED:
        with op.batch_alter_table(table) as b:
            b.alter_column(col, existing_type=sa.String(200), type_=sa.String(n))
