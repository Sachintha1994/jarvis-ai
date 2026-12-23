"""Add the briefing by email with a record of each one, and a limit for stored mail

Both are off until the owner turns them on.

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIME = sa.DateTime(timezone=True)
OLD_KEY = "uq_oauth_tokens_connected_account_id"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("briefing_email", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("users", sa.Column("keep_mail_days", sa.Integer(), nullable=True))
    op.create_check_constraint(op.f("ck_users_keep_mail_days"), "users", "keep_mail_days >= 30")
    op.add_column(
        "user_sessions",
        sa.Column("oauth_sending", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "oauth_tokens", sa.Column("purpose", sa.Text(), server_default="READ", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_oauth_tokens_purpose"), "oauth_tokens", "purpose IN ('READ', 'SEND')"
    )
    op.drop_constraint(op.f(OLD_KEY), "oauth_tokens", type_="unique")
    op.create_unique_constraint(op.f(OLD_KEY), "oauth_tokens", ["connected_account_id", "purpose"])
    op.create_table(
        "notification_logs",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("recipient", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("sent_at", TIME, nullable=True),
        sa.Column("created_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint("kind = 'BRIEFING'", name=op.f("ck_notification_logs_kind")),
        sa.CheckConstraint("channel = 'EMAIL'", name=op.f("ck_notification_logs_channel")),
        sa.CheckConstraint(
            "status IN ('SENDING', 'SENT', 'FAILED', 'UNCERTAIN')",
            name=op.f("ck_notification_logs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_notification_logs_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification_logs")),
        sa.UniqueConstraint(
            "user_id", "kind", "channel", "day", name=op.f("uq_notification_logs_user_id")
        ),
    )


def downgrade() -> None:
    """The permission to send goes with it, because the earlier version has no use for it."""
    op.drop_table("notification_logs")
    op.execute("DELETE FROM oauth_tokens WHERE purpose = 'SEND'")
    op.drop_constraint(op.f(OLD_KEY), "oauth_tokens", type_="unique")
    op.create_unique_constraint(op.f(OLD_KEY), "oauth_tokens", ["connected_account_id"])
    op.drop_constraint(op.f("ck_oauth_tokens_purpose"), "oauth_tokens", type_="check")
    op.drop_column("oauth_tokens", "purpose")
    op.drop_column("user_sessions", "oauth_sending")
    op.drop_constraint(op.f("ck_users_keep_mail_days"), "users", type_="check")
    op.drop_column("users", "keep_mail_days")
    op.drop_column("users", "briefing_email")
