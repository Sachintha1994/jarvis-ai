"""Allow several mailboxes of different kinds

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACCOUNT_COLUMNS = (
    ("client_id", sa.Text()),
    ("imap_host", sa.Text()),
    ("imap_port", sa.Integer()),
    ("imap_username", sa.Text()),
    ("secret_enc", sa.LargeBinary()),
    ("secret_key_version", sa.Integer()),
)
PROVIDER_CHECK = "ck_connected_accounts_provider"


def upgrade() -> None:
    for name, kind in ACCOUNT_COLUMNS:
        op.add_column("connected_accounts", sa.Column(name, kind, nullable=True))
    op.drop_constraint(op.f(PROVIDER_CHECK), "connected_accounts", type_="check")
    op.create_check_constraint(
        op.f(PROVIDER_CHECK),
        "connected_accounts",
        "provider IN ('GMAIL', 'OUTLOOK', 'IMAP', 'WHATSAPP')",
    )
    op.create_check_constraint(
        op.f("ck_connected_accounts_imap_server"),
        "connected_accounts",
        "provider <> 'IMAP' OR (imap_host IS NOT NULL AND imap_port IS NOT NULL "
        "AND imap_username IS NOT NULL)",
    )
    op.add_column("user_sessions", sa.Column("oauth_account_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_user_sessions_oauth_account_id_connected_accounts"),
        "user_sessions",
        "connected_accounts",
        ["oauth_account_id"],
        ["id"],
    )


def downgrade() -> None:
    """Fails while a mailbox of a new kind is stored, rather than deleting its mail."""
    op.drop_constraint(
        op.f("fk_user_sessions_oauth_account_id_connected_accounts"),
        "user_sessions",
        type_="foreignkey",
    )
    op.drop_column("user_sessions", "oauth_account_id")
    op.drop_constraint(
        op.f("ck_connected_accounts_imap_server"), "connected_accounts", type_="check"
    )
    op.drop_constraint(op.f(PROVIDER_CHECK), "connected_accounts", type_="check")
    op.create_check_constraint(
        op.f(PROVIDER_CHECK), "connected_accounts", "provider IN ('GMAIL', 'WHATSAPP')"
    )
    for name, _ in reversed(ACCOUNT_COLUMNS):
        op.drop_column("connected_accounts", name)
