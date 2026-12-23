"""Add WhatsApp messages, conversations and the deliveries they came in

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


SOURCE_CHECK = "ck_tasks_source"
TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "webhook_events",
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("payload_sha256", sa.LargeBinary(), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=True),
        sa.Column("received_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("processed_at", TIME, nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_events")),
        sa.UniqueConstraint("provider", "payload_sha256", name=op.f("uq_webhook_events_provider")),
    )
    op.create_table(
        "whatsapp_contacts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("wa_id", sa.Text(), nullable=True),
        sa.Column("meta_user_id", sa.Text(), nullable=True),
        sa.Column("profile_name", sa.Text(), nullable=False),
        sa.Column("created_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "wa_id IS NOT NULL OR meta_user_id IS NOT NULL",
            name=op.f("ck_whatsapp_contacts_has_id"),
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"], ["contacts.id"], name=op.f("fk_whatsapp_contacts_contact_id_contacts")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_whatsapp_contacts_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_whatsapp_contacts")),
        sa.UniqueConstraint(
            "meta_user_id", "user_id", name=op.f("uq_whatsapp_contacts_meta_user_id")
        ),
        sa.UniqueConstraint("user_id", "wa_id", name=op.f("uq_whatsapp_contacts_user_id")),
    )
    op.create_index(op.f("ix_whatsapp_contacts_contact_id"), "whatsapp_contacts", ["contact_id"])
    op.create_table(
        "conversations",
        sa.Column("connected_account_id", sa.Uuid(), nullable=False),
        sa.Column("whatsapp_contact_id", sa.Uuid(), nullable=False),
        sa.Column("last_message_at", TIME, nullable=False),
        sa.Column("priority", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("requires_reply", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("deadline", TIME, nullable=True),
        sa.Column("deadline_text", sa.Text(), nullable=True),
        sa.Column("failed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("handled_at", TIME, nullable=True),
        sa.Column("created_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "priority IN ('URGENT', 'IMPORTANT', 'NORMAL', 'SPAM')",
            name=op.f("ck_conversations_priority"),
        ),
        sa.ForeignKeyConstraint(
            ["connected_account_id"],
            ["connected_accounts.id"],
            name=op.f("fk_conversations_connected_account_id_connected_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["whatsapp_contact_id"],
            ["whatsapp_contacts.id"],
            name=op.f("fk_conversations_whatsapp_contact_id_whatsapp_contacts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint(
            "connected_account_id",
            "whatsapp_contact_id",
            name=op.f("uq_conversations_connected_account_id"),
        ),
    )
    op.create_index(
        "ix_conversations_last_message",
        "conversations",
        ["connected_account_id", "last_message_at", "id"],
    )
    op.create_index(
        op.f("ix_conversations_whatsapp_contact_id"), "conversations", ["whatsapp_contact_id"]
    )
    op.create_table(
        "whatsapp_messages",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("webhook_event_id", sa.Uuid(), nullable=False),
        sa.Column("wa_message_id", sa.Text(), nullable=False),
        sa.Column("message_type", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("sent_at", TIME, nullable=False),
        sa.Column("position", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("summarised_at", TIME, nullable=True),
        sa.Column("created_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "message_type IN ('TEXT', 'IMAGE', 'VIDEO', 'AUDIO', 'DOCUMENT', 'STICKER', "
            "'LOCATION', 'CONTACTS', 'OTHER')",
            name=op.f("ck_whatsapp_messages_message_type"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_whatsapp_messages_conversation_id_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["webhook_event_id"],
            ["webhook_events.id"],
            name=op.f("fk_whatsapp_messages_webhook_event_id_webhook_events"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_whatsapp_messages")),
        sa.UniqueConstraint("wa_message_id", name=op.f("uq_whatsapp_messages_wa_message_id")),
    )
    op.create_index(
        "ix_whatsapp_messages_sent", "whatsapp_messages", ["conversation_id", "sent_at", "position"]
    )
    op.create_index(
        "ix_whatsapp_messages_unread",
        "whatsapp_messages",
        ["conversation_id"],
        postgresql_where=sa.text("summarised_at IS NULL"),
    )
    op.create_index(
        op.f("ix_whatsapp_messages_webhook_event_id"), "whatsapp_messages", ["webhook_event_id"]
    )
    op.add_column("connected_accounts", sa.Column("display_name", sa.Text(), nullable=True))
    op.add_column("tasks", sa.Column("source_conversation_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_tasks_source_conversation_id"), "tasks", ["source_conversation_id"])
    op.create_foreign_key(
        op.f("fk_tasks_source_conversation_id_conversations"),
        "tasks",
        "conversations",
        ["source_conversation_id"],
        ["id"],
    )
    op.drop_constraint(op.f(SOURCE_CHECK), "tasks", type_="check")
    op.create_check_constraint(
        op.f(SOURCE_CHECK), "tasks", "source IN ('MANUAL', 'EMAIL', 'WHATSAPP', 'ASSISTANT')"
    )


def downgrade() -> None:
    """Fails while a task from WhatsApp is stored, rather than deleting it."""
    op.drop_constraint(op.f(SOURCE_CHECK), "tasks", type_="check")
    op.create_check_constraint(
        op.f(SOURCE_CHECK), "tasks", "source IN ('MANUAL', 'EMAIL', 'ASSISTANT')"
    )
    op.drop_constraint(
        op.f("fk_tasks_source_conversation_id_conversations"), "tasks", type_="foreignkey"
    )
    op.drop_index(op.f("ix_tasks_source_conversation_id"), table_name="tasks")
    op.drop_column("tasks", "source_conversation_id")
    op.drop_column("connected_accounts", "display_name")
    op.drop_index(op.f("ix_whatsapp_messages_webhook_event_id"), table_name="whatsapp_messages")
    op.drop_index(
        "ix_whatsapp_messages_unread",
        table_name="whatsapp_messages",
        postgresql_where=sa.text("summarised_at IS NULL"),
    )
    op.drop_index("ix_whatsapp_messages_sent", table_name="whatsapp_messages")
    op.drop_table("whatsapp_messages")
    op.drop_index(op.f("ix_conversations_whatsapp_contact_id"), table_name="conversations")
    op.drop_index("ix_conversations_last_message", table_name="conversations")
    op.drop_table("conversations")
    op.drop_index(op.f("ix_whatsapp_contacts_contact_id"), table_name="whatsapp_contacts")
    op.drop_table("whatsapp_contacts")
    op.drop_table("webhook_events")
