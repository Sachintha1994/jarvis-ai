"""Give each sign-in at Google or Microsoft its own row

Before, a session held one, so a second start ended the first. Sign-ins that are open during the
update have to be started again.

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIME = sa.DateTime(timezone=True)
OLD_KEY = "fk_user_sessions_oauth_account_id_connected_accounts"


def upgrade() -> None:
    op.create_table(
        "sign_ins",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("state_hash", sa.LargeBinary(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("sending", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("verifier_enc", sa.LargeBinary(), nullable=True),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("expires_at", TIME, nullable=False),
        sa.Column("used_at", TIME, nullable=True),
        sa.Column("result_status", sa.Integer(), nullable=True),
        sa.Column("result_detail", sa.Text(), nullable=True),
        sa.Column("created_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", TIME, server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"], ["user_sessions.id"], name=op.f("fk_sign_ins_session_id_user_sessions")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["connected_accounts.id"],
            name=op.f("fk_sign_ins_account_id_connected_accounts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sign_ins")),
        sa.UniqueConstraint("state_hash", name=op.f("uq_sign_ins_state_hash")),
    )
    op.create_index(op.f("ix_sign_ins_session_id"), "sign_ins", ["session_id"])
    op.create_index(op.f("ix_sign_ins_account_id"), "sign_ins", ["account_id"])
    op.drop_constraint(op.f(OLD_KEY), "user_sessions", type_="foreignkey")
    for column in (
        "oauth_account_id",
        "oauth_sending",
        "oauth_state_hash",
        "oauth_verifier_enc",
        "oauth_key_version",
        "oauth_expires_at",
    ):
        op.drop_column("user_sessions", column)


def downgrade() -> None:
    op.add_column("user_sessions", sa.Column("oauth_account_id", sa.Uuid(), nullable=True))
    op.add_column(
        "user_sessions",
        sa.Column("oauth_sending", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("user_sessions", sa.Column("oauth_state_hash", sa.LargeBinary(), nullable=True))
    op.add_column("user_sessions", sa.Column("oauth_verifier_enc", sa.LargeBinary(), nullable=True))
    op.add_column("user_sessions", sa.Column("oauth_key_version", sa.Integer(), nullable=True))
    op.add_column("user_sessions", sa.Column("oauth_expires_at", TIME, nullable=True))
    op.create_foreign_key(
        op.f(OLD_KEY), "user_sessions", "connected_accounts", ["oauth_account_id"], ["id"]
    )
    op.drop_index(op.f("ix_sign_ins_account_id"), table_name="sign_ins")
    op.drop_index(op.f("ix_sign_ins_session_id"), table_name="sign_ins")
    op.drop_table("sign_ins")
