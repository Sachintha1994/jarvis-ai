import re
import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from app.integrations.imap.client import ImapServer
from app.models import AccountStatus, ConnectedAccount, Provider
from app.schemas.dashboard import Counts
from app.services.mailboxes import NewMailbox

ADDRESS = r"^[^\s@<>\"',;:\\]+@[a-z0-9-]+(\.[a-z0-9-]+)+$"
HOST = r"^[a-z0-9-]+(\.[a-z0-9-]+)+$"
# These offer a permission that is limited to reading. A password would open everything.
READ_ONLY_INSTEAD = {
    "gmail.com": "Gmail",
    "googlemail.com": "Gmail",
    "outlook.com": "Outlook",
    "office365.com": "Outlook",
}

Address = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=ADDRESS)
]
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=r"^\S+$")
]


class _New(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    address: Address


class NewGmail(_New):
    """Each Gmail account needs its own Google project. See docs/email-setup.md."""

    provider: Literal["GMAIL"]
    client_id: Text
    client_secret: Annotated[SecretStr, Field(min_length=1, max_length=300)]

    def details(self) -> NewMailbox:
        secret = self.client_secret.get_secret_value().strip()
        return NewMailbox(Provider.GMAIL, self.address, self.client_id, secret)


class NewOutlook(_New):
    provider: Literal["OUTLOOK"]
    client_id: uuid.UUID

    def details(self) -> NewMailbox:
        return NewMailbox(Provider.OUTLOOK, self.address, str(self.client_id))


class NewImap(_New):
    provider: Literal["IMAP"]
    host: Annotated[
        str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=253, pattern=HOST)
    ]
    port: Annotated[int, Field(ge=1, le=65535)] = 993
    # The address, unless the provider gave another name
    username: Annotated[str | None, Field(max_length=254, pattern=r"^[^\x00-\x1f\x7f]+$")] = None
    password: Annotated[SecretStr, Field(min_length=1, max_length=300)]

    @field_validator("host")
    @classmethod
    def _prefer_read_only(cls, host: str) -> str:
        kind = READ_ONLY_INSTEAD.get(".".join(host.split(".")[-2:]))
        if kind:
            raise ValueError(f"Choose {kind} instead. It gives permission to read only.")
        return host

    @field_validator("password")
    @classmethod
    def _one_line(cls, password: SecretStr) -> SecretStr:
        if re.search(r"[\x00-\x1f\x7f]", password.get_secret_value()):
            raise ValueError("The password has characters that cannot be typed")
        return password

    def details(self) -> NewMailbox:
        server = ImapServer(self.host, self.port, self.username or self.address)
        secret = self.password.get_secret_value()
        return NewMailbox(Provider.IMAP, self.address, secret=secret, server=server)


type NewMailboxRequest = Annotated[NewGmail | NewOutlook | NewImap, Field(discriminator="provider")]


class MailboxResponse(BaseModel):
    """Never has a password, secret or token."""

    id: uuid.UUID
    provider: Provider
    address: str
    status: AccountStatus
    last_synced_at: datetime | None
    # What the owner typed, so that they need not type it again
    client_id: str | None
    host: str | None
    port: int | None
    username: str | None

    @classmethod
    def from_account(cls, account: ConnectedAccount) -> Self:
        return cls(
            id=account.id,
            provider=Provider(account.provider),
            address=account.external_account_id,
            status=AccountStatus(account.status),
            last_synced_at=account.last_synced_at,
            client_id=account.client_id,
            host=account.imap_host,
            port=account.imap_port,
            username=account.imap_username,
        )


class MailboxState(MailboxResponse):
    last_error: str | None


class MailboxFigures(MailboxResponse):
    counts: Counts


class DisconnectResponse(BaseModel):
    """`confirmed` is false when the permission or app password may still exist at the
    provider. Tokens and passwords here are deleted either way."""

    confirmed: bool
