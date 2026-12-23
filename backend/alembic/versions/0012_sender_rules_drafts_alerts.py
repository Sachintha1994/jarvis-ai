"""Add rules for senders, reply drafts and alerts for notifications

No rule exists until the owner makes one. Drafts are written for new mail from here on.

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reply_drafts",
        sa.Column("email_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), server_default="WAITING", nullable=False),
        sa.Column("wish", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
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
            "(status = 'READY') = (text IS NOT NULL)", name=op.f("ck_reply_drafts_text_when_ready")
        ),
        sa.CheckConstraint(
            "status IN ('WAITING', 'READY', 'FAILED')", name=op.f("ck_reply_drafts_status")
        ),
        sa.ForeignKeyConstraint(
            ["email_id"],
            ["emails.id"],
            name=op.f("fk_reply_drafts_email_id_emails"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reply_drafts")),
        sa.UniqueConstraint("email_id", name=op.f("uq_reply_drafts_email_id")),
        sa.UniqueConstraint("request_id", name=op.f("uq_reply_drafts_request_id")),
    )
    op.create_table(
        "alerts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("email_id", sa.Uuid(), nullable=True),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dedupe_key", sa.Text(), nullable=False),
        sa.Column("shown_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("kind IN ('URGENT', 'DEADLINE')", name=op.f("ck_alerts_kind")),
        sa.CheckConstraint(
            "num_nonnulls(email_id, task_id) = 1", name=op.f("ck_alerts_one_subject")
        ),
        sa.ForeignKeyConstraint(
            ["email_id"], ["emails.id"], name=op.f("fk_alerts_email_id_emails"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name=op.f("fk_alerts_task_id_tasks"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_alerts_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alerts")),
        sa.UniqueConstraint("user_id", "dedupe_key", name=op.f("uq_alerts_user_id")),
    )
    op.create_index(op.f("ix_alerts_email_id"), "alerts", ["email_id"], unique=False)
    op.create_index(op.f("ix_alerts_task_id"), "alerts", ["task_id"], unique=False)
    op.create_index(
        "ix_alerts_waiting",
        "alerts",
        ["user_id"],
        unique=False,
        postgresql_where=sa.text("shown_at IS NULL"),
    )
    op.add_column("email_addresses", sa.Column("rule_priority", sa.Text(), nullable=True))
    op.add_column(
        "email_addresses", sa.Column("rule_set_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_email_addresses_rule_priority"),
        "email_addresses",
        "rule_priority IN ('URGENT', 'IMPORTANT', 'NORMAL', 'SPAM')",
    )
    op.add_column(
        "users",
        sa.Column("draft_replies", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "draft_replies")
    op.drop_constraint(op.f("ck_email_addresses_rule_priority"), "email_addresses", type_="check")
    op.drop_column("email_addresses", "rule_set_at")
    op.drop_column("email_addresses", "rule_priority")
    op.drop_index(
        "ix_alerts_waiting", table_name="alerts", postgresql_where=sa.text("shown_at IS NULL")
    )
    op.drop_index(op.f("ix_alerts_task_id"), table_name="alerts")
    op.drop_index(op.f("ix_alerts_email_id"), table_name="alerts")
    op.drop_table("alerts")
    op.drop_table("reply_drafts")
