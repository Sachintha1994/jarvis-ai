"""Add the owner's own priority for an email

Empty until the owner chooses one. It wins over the model's.

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("emails", sa.Column("owner_priority", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_emails_owner_priority"),
        "emails",
        "owner_priority IN ('URGENT', 'IMPORTANT', 'NORMAL', 'SPAM')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_emails_owner_priority"), "emails", type_="check")
    op.drop_column("emails", "owner_priority")
