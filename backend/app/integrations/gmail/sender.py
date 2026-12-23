"""Sends one plain text email from the owner's Gmail to the owner. Nothing else is possible
here on purpose: there is a single address, and it is the mailbox itself."""

import base64
from email.message import EmailMessage
from email.policy import SMTP

import httpx2

from app.core.errors import PermanentJobError
from app.integrations.gmail.client import BASE_URL
from app.integrations.mail import (
    MailRateLimitError,
    MailRefusedError,
    MailUnauthorizedError,
    MailUnavailableError,
)

# Raised before anything was sent, so trying again cannot make a second copy
NOT_SENT = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout, httpx2.ProxyError)


class SendUncertainError(PermanentJobError):
    """The answer was lost, so the email may or may not have been sent."""

    code = "may_have_been_sent"


class GmailSender:
    def __init__(self, http: httpx2.AsyncClient, access_token: str, address: str) -> None:
        self._http = http
        self._headers = {"Authorization": f"Bearer {access_token}"}
        self.address = address

    async def send_to_self(self, subject: str, text: str) -> None:
        message = EmailMessage(policy=SMTP)
        message["From"] = message["To"] = self.address
        message["Subject"] = subject
        message.set_content(text)
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        try:
            response = await self._http.post(
                f"{BASE_URL}/messages/send", json={"raw": raw}, headers=self._headers
            )
        except NOT_SENT as exc:
            raise MailUnavailableError(type(exc).__name__) from exc
        except httpx2.TransportError as exc:
            raise SendUncertainError(type(exc).__name__) from exc
        if response.status_code == 401:
            raise MailUnauthorizedError
        if response.status_code == 429 or (
            response.status_code == 403 and "ateLimitExceeded" in response.text
        ):
            raise MailRateLimitError(delay_seconds=300)
        if response.status_code == 503:
            raise MailUnavailableError("503")
        if response.is_server_error:
            raise SendUncertainError(str(response.status_code))
        if not response.is_success:
            raise MailRefusedError(f"http_{response.status_code}")
