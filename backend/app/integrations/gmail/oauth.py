"""Google's OAuth 2.0 web server flow."""

import base64
import hashlib
from urllib.parse import urlencode

import httpx2

from app.integrations.gmail.client import GmailClient
from app.integrations.mail import Tokens, request_tokens

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
REVOKE_URL = "https://oauth2.googleapis.com/revoke"


async def revoke(http: httpx2.AsyncClient, token: str) -> bool:
    """Cancel the permission. False when Google did not confirm."""
    try:
        response = await http.post(REVOKE_URL, data={"token": token})
    except httpx2.TransportError:
        return False
    return response.is_success


def may_send(tokens: Tokens) -> bool:
    return SEND_SCOPE in tokens.scopes.split()


class GoogleOAuth:
    def __init__(
        self, http: httpx2.AsyncClient, client_id: str, client_secret: str, redirect_uri: str
    ) -> None:
        self._http = http
        self._client = {"client_id": client_id, "client_secret": client_secret}
        self._redirect_uri = redirect_uri

    def authorize_url(
        self, state: str, verifier: str, login_hint: str, *, sending: bool = False
    ) -> str:
        challenge = hashlib.sha256(verifier.encode()).digest()
        query = {
            "client_id": self._client["client_id"],
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            # With the permission to send alone, only the ID token says who signed in
            "scope": f"openid email {SEND_SCOPE}" if sending else GMAIL_SCOPE,
            "access_type": "offline",
            # Google returns a refresh token only when it asks for consent
            "prompt": "consent",
            "login_hint": login_hint,
            "state": state,
            "code_challenge": base64.urlsafe_b64encode(challenge).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def exchange(self, code: str, verifier: str) -> Tokens:
        return await self._request(
            grant_type="authorization_code",
            code=code,
            code_verifier=verifier,
            redirect_uri=self._redirect_uri,
        )

    async def refresh(self, refresh_token: str) -> Tokens:
        return await self._request(grant_type="refresh_token", refresh_token=refresh_token)

    async def addresses(self, tokens: Tokens) -> list[str]:
        return [(await GmailClient(self._http, tokens.access_token).profile()).email]

    def may_read(self, tokens: Tokens) -> bool:
        return GMAIL_SCOPE in tokens.scopes.split()

    async def _request(self, **fields: str) -> Tokens:
        return await request_tokens(self._http, TOKEN_URL, self._client | fields)
