"""Add tasks, memory, chat and daily briefings

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chat_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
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
            ["user_id"], ["users.id"], name=op.f("fk_chat_sessions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_sessions")),
    )
    op.create_index(op.f("ix_chat_sessions_user_id"), "chat_sessions", ["user_id"], unique=False)
    op.create_table(
        "daily_briefings",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("briefing_date", sa.Date(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("wording", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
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
            ["user_id"], ["users.id"], name=op.f("fk_daily_briefings_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_daily_briefings")),
        sa.UniqueConstraint("user_id", "briefing_date", name=op.f("uq_daily_briefings_user_id")),
    )
    op.create_table(
        "memory_records",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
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
            ["user_id"], ["users.id"], name=op.f("fk_memory_records_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_records")),
    )
    op.create_index(op.f("ix_memory_records_user_id"), "memory_records", ["user_id"], unique=False)
    op.create_table(
        "chat_messages",
        sa.Column("chat_session_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("reply_to", sa.Uuid(), nullable=True),
        sa.Column(
            "sources",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("approval_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint("role IN ('USER', 'ASSISTANT')", name=op.f("ck_chat_messages_role")),
        sa.ForeignKeyConstraint(
            ["approval_id"], ["approvals.id"], name=op.f("fk_chat_messages_approval_id_approvals")
        ),
        sa.ForeignKeyConstraint(
            ["chat_session_id"],
            ["chat_sessions.id"],
            name=op.f("fk_chat_messages_chat_session_id_chat_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["reply_to"], ["chat_messages.id"], name=op.f("fk_chat_messages_reply_to_chat_messages")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
        sa.UniqueConstraint("reply_to", name=op.f("uq_chat_messages_reply_to")),
    )
    op.create_index(
        op.f("ix_chat_messages_approval_id"), "chat_messages", ["approval_id"], unique=False
    )
    op.create_index(
        "ix_chat_messages_session_created",
        "chat_messages",
        ["chat_session_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "tasks",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default="PENDING", nullable=False),
        sa.Column("priority", sa.Text(), server_default="MEDIUM", nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source", sa.Text(), server_default="MANUAL", nullable=False),
        sa.Column("source_email_id", sa.Uuid(), nullable=True),
        sa.Column("dedupe_key", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("priority IN ('HIGH', 'MEDIUM', 'LOW')", name=op.f("ck_tasks_priority")),
        sa.CheckConstraint(
            "source IN ('MANUAL', 'EMAIL', 'ASSISTANT')", name=op.f("ck_tasks_source")
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')",
            name=op.f("ck_tasks_status"),
        ),
        sa.ForeignKeyConstraint(
            ["source_email_id"], ["emails.id"], name=op.f("fk_tasks_source_email_id_emails")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_tasks_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
        sa.UniqueConstraint("user_id", "dedupe_key", name=op.f("uq_tasks_user_id")),
    )
    op.create_index(op.f("ix_tasks_source_email_id"), "tasks", ["source_email_id"], unique=False)
    op.create_index(
        "ix_tasks_user_status_due", "tasks", ["user_id", "status", "due_at"], unique=False
    )
    op.add_column(
        "jobs", sa.Column("priority", sa.Integer(), server_default=sa.text("0"), nullable=False)
    )
    op.add_column(
        "users",
        sa.Column("briefing_time", sa.Time(), server_default=sa.text("'07:00'"), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("briefing_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    # Tasks for the action items that mail analysis has stored since Phase 3. The worker
    # uses the same keys, so it does not add them again.
    op.execute(
        """
        INSERT INTO tasks
            (user_id, title, priority, due_at, source, source_email_id, dedupe_key)
        SELECT a.user_id, item.title,
               CASE s.priority WHEN 'URGENT' THEN 'HIGH' WHEN 'IMPORTANT' THEN 'MEDIUM'
                               ELSE 'LOW' END,
               s.deadline, 'EMAIL', e.id, 'email:' || e.id || ':' || (item.place - 1)
        FROM email_summaries s
        JOIN emails e ON e.id = s.email_id
        JOIN connected_accounts a ON a.id = e.connected_account_id
        CROSS JOIN LATERAL jsonb_array_elements_text(s.action_items)
            WITH ORDINALITY AS item(title, place)
        WHERE s.model <> 'sample' AND s.priority <> 'SPAM'
        """
    )


def downgrade() -> None:
    op.drop_column("users", "briefing_enabled")
    op.drop_column("users", "briefing_time")
    op.drop_column("jobs", "priority")
    op.drop_index("ix_tasks_user_status_due", table_name="tasks")
    op.drop_index(op.f("ix_tasks_source_email_id"), table_name="tasks")
    op.drop_table("tasks")
    op.drop_index("ix_chat_messages_session_created", table_name="chat_messages")
    op.drop_index(op.f("ix_chat_messages_approval_id"), table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index(op.f("ix_memory_records_user_id"), table_name="memory_records")
    op.drop_table("memory_records")
    op.drop_table("daily_briefings")
    op.drop_index(op.f("ix_chat_sessions_user_id"), table_name="chat_sessions")
    op.drop_table("chat_sessions")
