"""Microsoft's OAuth 2.0 flow, for Outlook.com and Microsoft 365. Jarvis is a public client,
so there is no secret that could run out or be stolen."""

import base64
import hashlib
from urllib.parse import urlencode

import httpx2

from app.integrations.mail import Tokens, request_tokens, signed_in_as

BASE_URL = "https://login.microsoftonline.com/common/oauth2/v2.0"
MAIL_SCOPE = "Mail.Read"
SCOPES = f"openid email profile offline_access https://graph.microsoft.com/{MAIL_SCOPE}"


class MicrosoftOAuth:
    def __init__(self, http: httpx2.AsyncClient, client_id: str, redirect_uri: str) -> None:
        self._http = http
        self._client_id = client_id
        self._redirect_uri = redirect_uri

    def authorize_url(self, state: str, verifier: str, login_hint: str) -> str:
        challenge = hashlib.sha256(verifier.encode()).digest()
        query = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "response_mode": "query",
            "scope": SCOPES,
            "login_hint": login_hint,
            "state": state,
            "code_challenge": base64.urlsafe_b64encode(challenge).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        return f"{BASE_URL}/authorize?{urlencode(query)}"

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
        return signed_in_as(tokens, "email", "preferred_username")

    def may_read(self, tokens: Tokens) -> bool:
        return any(scope.endswith(MAIL_SCOPE) for scope in tokens.scopes.split())

    async def _request(self, **fields: str) -> Tokens:
        form = {"client_id": self._client_id, "scope": SCOPES, **fields}
        return await request_tokens(self._http, f"{BASE_URL}/token", form)
