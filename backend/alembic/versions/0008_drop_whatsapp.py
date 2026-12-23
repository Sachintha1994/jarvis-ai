"""Drop the empty WhatsApp tables

WhatsApp is out of scope, and the owner approved deleting the tables while they are empty.
If anything was ever stored in them, everything stays as it is and the program works without
them.

Revision ID: 0008
Revises: 0007
"""

import runpy
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROVIDER_CHECK = "ck_connected_accounts_provider"
HOLDS_DATA = """
SELECT EXISTS (SELECT FROM whatsapp_messages)
    OR EXISTS (SELECT FROM conversations)
    OR EXISTS (SELECT FROM whatsapp_contacts)
    OR EXISTS (SELECT FROM webhook_events)
    OR EXISTS (SELECT FROM connected_accounts WHERE provider = 'WHATSAPP')
    OR EXISTS (SELECT FROM connected_accounts WHERE display_name IS NOT NULL)
    OR EXISTS (SELECT FROM tasks WHERE source = 'WHATSAPP')
"""


def _tables() -> dict[str, Any]:
    """The migration that made them knows how to make and drop them."""
    return runpy.run_path(str(Path(__file__).with_name("0006_whatsapp.py")))


def _allow_providers(names: str) -> None:
    op.drop_constraint(op.f(PROVIDER_CHECK), "connected_accounts", type_="check")
    op.create_check_constraint(op.f(PROVIDER_CHECK), "connected_accounts", f"provider IN ({names})")


def upgrade() -> None:
    if op.get_bind().scalar(sa.text(HOLDS_DATA)):
        return
    _tables()["downgrade"]()
    _allow_providers("'GMAIL', 'OUTLOOK', 'IMAP'")


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("whatsapp_messages"):
        return
    _tables()["upgrade"]()
    _allow_providers("'GMAIL', 'OUTLOOK', 'IMAP', 'WHATSAPP'")
