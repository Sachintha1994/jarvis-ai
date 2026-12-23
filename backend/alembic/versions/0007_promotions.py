"""Take Gmail's promotions out of the important mail and off the task list

Until now an offer with a closing date became important and turned into a task. The mail
itself does not change, and the tasks are cancelled, not deleted.

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROMOTIONS = "SELECT id FROM emails WHERE labels @> '[\"CATEGORY_PROMOTIONS\"]'"


def upgrade() -> None:
    op.execute(
        "UPDATE tasks SET status = 'CANCELLED', remind_at = NULL, updated_at = now() "  # noqa: S608
        f"WHERE status = 'PENDING' AND source = 'EMAIL' AND source_email_id IN ({PROMOTIONS})"
    )
    op.execute(
        "UPDATE email_summaries SET priority = 'NORMAL', requires_reply = false, "  # noqa: S608
        "action_items = '[]', deadline = NULL, deadline_text = NULL, updated_at = now() "
        f"WHERE priority <> 'SPAM' AND email_id IN ({PROMOTIONS})"
    )
    op.execute(
        "UPDATE jobs SET priority = -1 "  # noqa: S608
        "WHERE kind = 'email_analysis' AND status = 'QUEUED' "
        f"AND payload->>'email_id' IN (SELECT id::text FROM ({PROMOTIONS}) AS promotions)"
    )


def downgrade() -> None:
    """The earlier judgements are gone. The next version of the program does not need them."""
