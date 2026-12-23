"""Add sessions, connected accounts, contacts and emails

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "connected_accounts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("external_account_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("sync_cursor", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "provider IN ('GMAIL', 'WHATSAPP')", name=op.f("ck_connected_accounts_provider")
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'NEEDS_REAUTH', 'DISCONNECTED')",
            name=op.f("ck_connected_accounts_status"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_connected_accounts_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connected_accounts")),
        sa.UniqueConstraint(
            "user_id", "provider", "external_account_id", name=op.f("uq_connected_accounts_user_id")
        ),
    )
    op.create_table(
        "contacts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("importance", sa.Text(), server_default="NORMAL", nullable=False),
        sa.Column("importance_source", sa.Text(), server_default="INFERRED", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "importance IN ('HIGH', 'NORMAL', 'LOW')", name=op.f("ck_contacts_importance")
        ),
        sa.CheckConstraint(
            "importance_source IN ('OWNER', 'INFERRED')", name=op.f("ck_contacts_importance_source")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_contacts_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contacts")),
    )
    op.create_index(op.f("ix_contacts_user_id"), "contacts", ["user_id"], unique=False)
    op.create_table(
        "user_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("oauth_state_hash", sa.LargeBinary(), nullable=True),
        sa.Column("oauth_verifier_enc", sa.LargeBinary(), nullable=True),
        sa.Column("oauth_key_version", sa.Integer(), nullable=True),
        sa.Column("oauth_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_sessions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_sessions_token_hash")),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.create_table(
        "email_addresses",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["contact_id"], ["contacts.id"], name=op.f("fk_email_addresses_contact_id_contacts")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_email_addresses_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_addresses")),
        sa.UniqueConstraint("user_id", "address", name=op.f("uq_email_addresses_user_id")),
    )
    op.create_index(
        op.f("ix_email_addresses_contact_id"), "email_addresses", ["contact_id"], unique=False
    )
    op.create_table(
        "oauth_tokens",
        sa.Column("connected_account_id", sa.Uuid(), nullable=False),
        sa.Column("access_token_enc", sa.LargeBinary(), nullable=False),
        sa.Column("refresh_token_enc", sa.LargeBinary(), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("scopes", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["connected_account_id"],
            ["connected_accounts.id"],
            name=op.f("fk_oauth_tokens_connected_account_id_connected_accounts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_oauth_tokens")),
        sa.UniqueConstraint(
            "connected_account_id", name=op.f("uq_oauth_tokens_connected_account_id")
        ),
    )
    op.create_table(
        "emails",
        sa.Column("connected_account_id", sa.Uuid(), nullable=False),
        sa.Column("sender_id", sa.Uuid(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("gmail_message_id", sa.Text(), nullable=False),
        sa.Column("gmail_thread_id", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("snippet", sa.Text(), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=True),
        sa.Column("recipients", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("labels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processing_status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "direction IN ('INCOMING', 'OUTGOING')", name=op.f("ck_emails_direction")
        ),
        sa.CheckConstraint(
            "processing_status IN ('PENDING', 'ANALYSED', 'FAILED', 'NOT_NEEDED')",
            name=op.f("ck_emails_processing_status"),
        ),
        sa.ForeignKeyConstraint(
            ["connected_account_id"],
            ["connected_accounts.id"],
            name=op.f("fk_emails_connected_account_id_connected_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"], ["email_addresses.id"], name=op.f("fk_emails_sender_id_email_addresses")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_emails")),
        sa.UniqueConstraint(
            "connected_account_id", "gmail_message_id", name=op.f("uq_emails_connected_account_id")
        ),
    )
    op.create_index(
        "ix_emails_account_received",
        "emails",
        ["connected_account_id", "received_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_emails_recipients", "emails", ["recipients"], unique=False, postgresql_using="gin"
    )
    op.create_index(op.f("ix_emails_sender_id"), "emails", ["sender_id"], unique=False)
    op.create_index(
        "ix_emails_thread", "emails", ["connected_account_id", "gmail_thread_id"], unique=False
    )
    op.create_table(
        "email_summaries",
        sa.Column("email_id", sa.Uuid(), nullable=False),
        sa.Column("priority", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("requires_reply", sa.Boolean(), nullable=False),
        sa.Column("action_items", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deadline_text", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "priority IN ('URGENT', 'IMPORTANT', 'NORMAL', 'SPAM')",
            name=op.f("ck_email_summaries_priority"),
        ),
        sa.ForeignKeyConstraint(
            ["email_id"], ["emails.id"], name=op.f("fk_email_summaries_email_id_emails")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_summaries")),
        sa.UniqueConstraint("email_id", name=op.f("uq_email_summaries_email_id")),
    )
    op.create_index(
        op.f("ix_email_summaries_priority"), "email_summaries", ["priority"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_email_summaries_priority"), table_name="email_summaries")
    op.drop_table("email_summaries")
    op.drop_index("ix_emails_thread", table_name="emails")
    op.drop_index(op.f("ix_emails_sender_id"), table_name="emails")
    op.drop_index("ix_emails_recipients", table_name="emails", postgresql_using="gin")
    op.drop_index("ix_emails_account_received", table_name="emails")
    op.drop_table("emails")
    op.drop_table("oauth_tokens")
    op.drop_index(op.f("ix_email_addresses_contact_id"), table_name="email_addresses")
    op.drop_table("email_addresses")
    op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_index(op.f("ix_contacts_user_id"), table_name="contacts")
    op.drop_table("contacts")
    op.drop_table("connected_accounts")
