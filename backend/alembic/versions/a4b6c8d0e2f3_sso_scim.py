"""Phase 17 B: OIDC single sign-on (sso_providers, sso_login_states, sso_identities) and SCIM 2.0
provisioning (scim_links: externalId and the sign-in block an identity provider sets)

Revision ID: a4b6c8d0e2f3
Revises: f2a4b6c8d0e1
"""
import sqlalchemy as sa
from alembic import op

revision = "a4b6c8d0e2f3"
down_revision = "f2a4b6c8d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sso_providers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="generic"),
        sa.Column("issuer", sa.String(300), nullable=False),
        sa.Column("client_id", sa.String(300), nullable=False),
        sa.Column("client_secret_enc", sa.Text(), nullable=True),
        sa.Column("scopes", sa.String(300), nullable=False, server_default="openid email profile"),
        sa.Column("allowed_domains", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("password_off", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("last_test_at", sa.DateTime(), nullable=True),
        sa.Column("last_test_ok", sa.Boolean(), nullable=True),
        sa.Column("last_test_message", sa.String(300), nullable=True),
    )
    op.create_index("ix_sso_providers_id", "sso_providers", ["id"])

    op.create_table(
        "sso_login_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state", sa.String(64), nullable=False),
        sa.Column("nonce", sa.String(64), nullable=False),
        sa.Column("code_verifier", sa.String(128), nullable=False),
        sa.Column("provider_id", sa.Integer(), sa.ForeignKey("sso_providers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("redirect_uri", sa.String(400), nullable=False),
        sa.Column("next_path", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_sso_login_states_id", "sso_login_states", ["id"])
    op.create_index("ix_sso_login_states_state", "sso_login_states", ["state"], unique=True)

    op.create_table(
        "sso_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_id", sa.Integer(), sa.ForeignKey("sso_providers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("provider_id", "subject", name="uq_sso_identity_subject"),
    )
    op.create_index("ix_sso_identities_id", "sso_identities", ["id"])
    op.create_index("ix_sso_identities_employee_id", "sso_identities", ["employee_id"])

    op.create_table(
        "scim_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=True),
        sa.Column("api_key_id", sa.Integer(), sa.ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True),
        sa.Column("given_name", sa.String(100), nullable=True),
        sa.Column("family_name", sa.String(100), nullable=True),
        sa.Column("blocked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_scim_links_id", "scim_links", ["id"])
    op.create_index("ix_scim_links_employee_id", "scim_links", ["employee_id"], unique=True)
    op.create_index("ix_scim_links_external_id", "scim_links", ["external_id"])


def downgrade() -> None:
    op.drop_table("scim_links")
    op.drop_table("sso_identities")
    op.drop_table("sso_login_states")
    op.drop_table("sso_providers")
