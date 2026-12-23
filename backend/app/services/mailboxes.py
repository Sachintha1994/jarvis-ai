"""The mailboxes the owner connected, and their passwords and tokens.

A mailbox is read only when it is the one in GMAIL_ADDRESS or when the owner added its address
here. Signing in with any other account by mistake is refused.
"""

import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import httpx2
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import EncryptionKeyError, TokenCipher
from app.core.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PermanentJobError,
    ServiceUnavailableError,
)
from app.core.logging import get_logger
from app.database.session import Database
from app.integrations.gmail.client import GmailClient
from app.integrations.gmail.oauth import GoogleOAuth, may_send, revoke
from app.integrations.gmail.sender import GmailSender
from app.integrations.imap.client import (
    CertificateError,
    Connect,
    ImapClient,
    ImapServer,
    PasswordRefusedError,
    connect_with_tls,
)
from app.integrations.mail import (
    MailRefusedError,
    MailSource,
    MailUnavailableError,
    Tokens,
    signed_in_as,
)
from app.integrations.outlook.client import OutlookClient
from app.integrations.outlook.oauth import MicrosoftOAuth
from app.models import (
    AccountStatus,
    ConnectedAccount,
    OAuthToken,
    Provider,
    SignIn,
    TokenPurpose,
    User,
)
from app.repositories.accounts import AccountRepository
from app.repositories.jobs import JobRepository
from app.repositories.users import SessionRepository
from app.services.audit import Actor, record_audit
from app.services.auth import CurrentSession, hash_token

logger = get_logger(__name__)

# Enough for a password, a second factor and Google's warning about an unverified app
SIGN_IN_LIFETIME = timedelta(minutes=30)
# How long the answer is known when the browser loads the page again
SIGN_IN_KEPT = timedelta(days=1)
REFRESH_BEFORE_EXPIRY = timedelta(minutes=5)
# The kind of job that emails the briefing, see delivery.py
DELIVERY_JOB = "briefing_email"
COMPANIES = {Provider.GMAIL: "Google", Provider.OUTLOOK: "Microsoft"}


class NeedsReauthError(PermanentJobError):
    code = "mailbox_needs_sign_in"


class MailboxNotAllowedError(PermanentJobError):
    code = "mailbox_not_allowed"


class SendingNotAllowedError(PermanentJobError):
    """The owner has not given the permission to send, or took it back at Google."""

    code = "sending_not_allowed"


@dataclass(frozen=True)
class Connected:
    address: str
    # The permission to email the briefing, not to read
    sending: bool
    # This sign-in had already worked, and nothing was done again
    repeated: bool = False


@dataclass(frozen=True, repr=False)
class _Taken:
    """What was stored when the sign-in started."""

    account_id: uuid.UUID | None
    sending: bool
    verifier_enc: bytes
    key_version: int


@dataclass(frozen=True, repr=False)
class NewMailbox:
    provider: Provider
    address: str
    client_id: str | None = None
    # Google's client secret, or the IMAP password
    secret: str | None = None
    server: ImapServer | None = None


class Mailboxes:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        http: httpx2.AsyncClient,
        connect_imap: Connect = connect_with_tls,
    ) -> None:
        self._database = database
        self._settings = settings
        self._http = http
        self._connect_imap = connect_imap

    @property
    def main_address(self) -> str:
        return self._settings.gmail_address

    async def add(self, user_id: uuid.UUID, new: NewMailbox) -> ConnectedAccount:
        """Add a mailbox, or replace the details of one. IMAP is connected at once. Google and
        Microsoft need a sign-in next."""
        self._check_encryption()
        if new.provider == Provider.GMAIL and new.address == self._settings.gmail_address:
            raise ConflictError("This mailbox is already set up in .env. Choose Connect Gmail.")
        if new.server is not None:
            await self._try_imap(new.server, new.secret or "")
        async with self._database.session() as session:
            accounts = AccountRepository(session)
            for other in await accounts.connected(user_id):
                if other.external_account_id == new.address and other.provider != new.provider:
                    raise ConflictError("This address is already connected in another way.")
            server = new.server
            account = await accounts.save(
                user_id,
                new.provider,
                new.address,
                status=AccountStatus.ACTIVE if server else AccountStatus.NEEDS_REAUTH,
                client_id=new.client_id,
                imap_host=server and server.host,
                imap_port=server and server.port,
                imap_username=server and server.username,
            )
            if new.secret is not None:
                cipher = self._cipher()
                account.secret_enc = cipher.encrypt(new.secret, f"{account.id}:secret")
                account.secret_key_version = cipher.current_version
            self._audit(session, account, "mailbox.added")
            await session.commit()
        return account

    async def start_connect(
        self, current: CurrentSession, account_id: uuid.UUID | None, *, sending: bool = False
    ) -> str:
        """Return the sign-in address of Google or Microsoft. The answer must come back to the
        same session. Without an account, this is about the mailbox in the settings.

        `sending` asks for the permission to email the owner, which is only for that mailbox."""
        if account_id is None:
            self._check_main_mailbox()
        async with self._database.session() as session:
            account = await self._find(session, account_id, current.user_id)
            if sending:
                await self._main_account(session, current.user_id)
            try:
                oauth = self._oauth(account)
            except (MailboxNotAllowedError, NeedsReauthError) as exc:
                raise ConflictError(
                    "This mailbox has no sign-in details any more. Add it again."
                ) from exc
            state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
            cipher = self._cipher()
            now = datetime.now(UTC)
            await SessionRepository(session).forget_sign_ins(current.user_id, now - SIGN_IN_KEPT)
            session.add(
                SignIn(
                    session_id=current.id,
                    state_hash=hash_token(state),
                    account_id=account_id,
                    sending=sending,
                    verifier_enc=cipher.encrypt(verifier, f"{current.id}:verifier"),
                    key_version=cipher.current_version,
                    expires_at=now + SIGN_IN_LIFETIME,
                )
            )
            await session.commit()
        if sending and isinstance(oauth, GoogleOAuth):
            return oauth.authorize_url(state, verifier, self.main_address, sending=True)
        return oauth.authorize_url(state, verifier, self._address(account))

    async def finish_connect(
        self, current: CurrentSession, provider: Provider, state: str, code: str
    ) -> Connected:
        """Store the connection or the permission to send. A browser may load this page twice.
        Then nothing is done again, and the answer is the one of the first time."""
        self._check_encryption()
        async with self._database.session() as session:
            sign_in = await SessionRepository(session).lock_sign_in(current.id, hash_token(state))
            if sign_in is None:
                raise ConflictError("Jarvis does not know this sign-in. Start again.")
            if sign_in.used_at is not None:
                return await self._earlier_result(session, sign_in, current.user_id)
            if sign_in.expires_at <= datetime.now(UTC) or sign_in.verifier_enc is None:
                raise ConflictError("This sign-in took too long and has expired. Start again.")
            taken = _Taken(
                sign_in.account_id, sign_in.sending, sign_in.verifier_enc, sign_in.key_version
            )
            # Used up from here on, whatever happens next
            sign_in.used_at, sign_in.verifier_enc = datetime.now(UTC), None
            await session.commit()
        try:
            connected = await self._connect(current, provider, taken, code)
        except AppError as exc:
            logger.warning(
                "sign_in_failed", provider=provider, sending=taken.sending, code=exc.code
            )
            await self._keep_result(sign_in.id, exc.status, exc.detail)
            raise
        await self._keep_result(sign_in.id, HTTPStatus.OK, None)
        return connected

    async def _keep_result(
        self, sign_in_id: uuid.UUID, status: HTTPStatus, detail: str | None
    ) -> None:
        async with self._database.session() as session:
            sign_in = await session.get(SignIn, sign_in_id)
            if sign_in is not None:
                sign_in.result_status, sign_in.result_detail = status, detail
                await session.commit()

    async def _earlier_result(
        self, session: AsyncSession, sign_in: SignIn, user_id: uuid.UUID
    ) -> Connected:
        if sign_in.result_status is None:
            raise ConflictError(
                "This sign-in is still being finished. Look in Jarvis in a moment, and start again "
                "if nothing changed."
            )
        if sign_in.result_status == HTTPStatus.OK:
            account = await self._find(session, sign_in.account_id, user_id)
            return Connected(self._address(account), sign_in.sending, repeated=True)
        error = AppError(sign_in.result_detail or "")
        error.status = HTTPStatus(sign_in.result_status)
        raise error

    async def _connect(
        self, current: CurrentSession, provider: Provider, taken: _Taken, code: str
    ) -> Connected:
        async with self._database.session() as session:
            account = await self._find(session, taken.account_id, current.user_id)
        if account is not None and account.provider != provider:
            raise ConflictError("This sign-in belongs to another kind of mailbox. Start again.")
        company, address = COMPANIES[provider], self._address(account)
        oauth = self._oauth(account)
        try:
            verifier = self._cipher().decrypt(
                taken.verifier_enc, f"{current.id}:verifier", taken.key_version
            )
            tokens = await oauth.exchange(code, verifier)
            if taken.sending and not may_send(tokens):
                raise ForbiddenError("Permission to send was not given. Start again.")
            if not taken.sending and not oauth.may_read(tokens):
                raise ForbiddenError("Permission to read the mail was not given. Start again.")
            if tokens.refresh_token is None:
                raise ConflictError(f"{company} gave no lasting permission. Start again.")
            signed_in = (
                signed_in_as(tokens, "email") if taken.sending else await oauth.addresses(tokens)
            )
        except MailRefusedError as exc:
            logger.warning("sign_in_refused", provider=provider, reason=exc.reason)
            hint = (
                "Check the client ID and secret, and that the Gmail API is enabled."
                if provider == Provider.GMAIL
                else "Check the application ID and the redirect address."
            )
            raise ConflictError(f"{company} refused the connection ({exc.reason}). {hint}") from exc
        except MailUnavailableError as exc:
            raise ServiceUnavailableError(f"{company} did not answer. Start again.") from exc
        if address not in signed_in:
            # Cancelling would also end what that account allowed elsewhere in Jarvis
            if provider == Provider.GMAIL and not taken.sending:
                await revoke(self._http, tokens.refresh_token)
            raise ForbiddenError(
                f"You signed in as {signed_in[0] if signed_in else 'another account'}, which is "
                f"not the mailbox {address}, so it was not connected. Start again and choose the "
                "right account."
            )
        if taken.sending:
            await self._allow_sending(current.user_id, tokens, tokens.refresh_token)
            return Connected(address, sending=True)
        async with self._database.session() as session:
            accounts = AccountRepository(session)
            if account is not None:
                # It may have been disconnected in another window meanwhile
                await self._find(session, account.id, current.user_id)
            saved = await accounts.save(
                current.user_id, provider, address, status=AccountStatus.ACTIVE
            )
            token = await accounts.lock_token(saved.id)
            if token is None:
                token = OAuthToken(connected_account_id=saved.id)
                session.add(token)
            self._fill(token, tokens, tokens.refresh_token)
            self._audit(session, saved, "mailbox.connected")
            await session.commit()
        return Connected(address, sending=False)

    async def _allow_sending(self, user_id: uuid.UUID, tokens: Tokens, refresh_token: str) -> None:
        """The owner went to Google for this, so the email is on from here."""
        async with self._database.session() as session:
            account = await self._main_account(session, user_id)
            token = await AccountRepository(session).lock_token(account.id, TokenPurpose.SEND)
            if token is None:
                token = OAuthToken(connected_account_id=account.id, purpose=TokenPurpose.SEND)
                session.add(token)
            self._fill(token, tokens, refresh_token)
            owner = await session.get_one(User, user_id)
            owner.briefing_email = True
            # An email that waited for this permission goes out now
            await JobRepository(session).restart(DELIVERY_JOB, user_id)
            self._audit(session, account, "sending.allowed")
            await session.commit()

    async def _main_account(self, session: AsyncSession, user_id: uuid.UUID) -> ConnectedAccount:
        account = await AccountRepository(session).main(user_id, self.main_address)
        if account is None:
            raise ConflictError("Connect Gmail first, under Integrations.")
        return account

    async def sender(self, user_id: uuid.UUID) -> GmailSender:
        """Can only email the owner."""
        async with self._database.session() as session:
            account = await AccountRepository(session).main(user_id, self.main_address)
        if account is None:
            raise SendingNotAllowedError
        token = await self._access_token(account.id, TokenPurpose.SEND)
        return GmailSender(self._http, token, account.external_account_id)

    async def disconnect(self, user_id: uuid.UUID, account_id: uuid.UUID | None = None) -> bool:
        """Cancel the permission and delete tokens and passwords, for one mailbox or for all.
        Returns False when the permission may still exist at the provider. What is stored here
        is deleted either way."""
        confirmed = True
        async with self._database.session() as session:
            accounts = AccountRepository(session)
            connected = [
                account
                for account in await accounts.connected(user_id)
                if account_id in {None, account.id}
            ]
            if not connected:
                raise ConflictError("This mailbox is not connected")
            for account in connected:
                token = await accounts.lock_token(account.id)
                if token is not None:
                    confirmed = await self._revoke(account, token) and confirmed
                    await session.delete(token)
                    # Google cancels everything the account allowed at once
                    sending = await accounts.lock_token(account.id, TokenPurpose.SEND)
                    if sending is not None:
                        await session.delete(sending)
                        (await session.get_one(User, user_id)).briefing_email = False
                elif account.provider == Provider.IMAP:
                    confirmed = False
                account.secret_enc = account.secret_key_version = None
                account.status = AccountStatus.DISCONNECTED
                self._audit(session, account, "mailbox.disconnected")
            await session.commit()
        return confirmed

    async def _revoke(self, account: ConnectedAccount, token: OAuthToken) -> bool:
        """Only Google can be asked. Microsoft's permissions and app passwords are for the
        owner to remove."""
        if account.provider != Provider.GMAIL:
            return False
        try:
            return await revoke(self._http, self._decrypt(token, "refresh_token"))
        except EncryptionKeyError:
            return False

    @asynccontextmanager
    async def open(self, account_id: uuid.UUID) -> AsyncIterator[MailSource]:
        """The mail of a mailbox, ready to read."""
        async with self._database.session() as session:
            account = await session.get_one(ConnectedAccount, account_id)
        if account.status != AccountStatus.ACTIVE:
            raise NeedsReauthError
        if account.provider != Provider.IMAP:
            token = await self._access_token(account_id)
            kind = GmailClient if account.provider == Provider.GMAIL else OutlookClient
            yield kind(self._http, token)
            return
        try:
            client = await ImapClient.open(
                _server(account), self._secret(account), self._connect_imap
            )
        except PasswordRefusedError as exc:
            await self._permission_lost(account_id)
            raise NeedsReauthError from exc
        try:
            yield client
        finally:
            await client.close()

    async def renew_sending(self, user_id: uuid.UUID) -> None:
        async with self._database.session() as session:
            account = await AccountRepository(session).main(user_id, self.main_address)
        if account is not None:
            await self.drop_access_token(account.id, TokenPurpose.SEND)

    async def drop_access_token(
        self, account_id: uuid.UUID, purpose: TokenPurpose = TokenPurpose.READ
    ) -> None:
        """The provider refused it, so renew it next time."""
        async with self._database.session() as session:
            token = await AccountRepository(session).lock_token(account_id, purpose)
            if token is not None:
                token.expires_at = datetime.now(UTC)
            await session.commit()

    async def _access_token(
        self, account_id: uuid.UUID, purpose: TokenPurpose = TokenPurpose.READ
    ) -> str:
        """A working access token, renewed when it is about to expire."""
        async with self._database.session() as session:
            # Locked, so two jobs do not renew at the same time
            token = await AccountRepository(session).lock_token(account_id, purpose)
            account = await session.get_one(ConnectedAccount, account_id)
            lost = SendingNotAllowedError if purpose is TokenPurpose.SEND else NeedsReauthError
            if token is None:
                raise lost
            oauth = self._oauth(account)
            if token.expires_at - REFRESH_BEFORE_EXPIRY > datetime.now(UTC):
                return self._decrypt(token, "access_token")
            refresh_token = self._decrypt(token, "refresh_token")
            try:
                tokens = await oauth.refresh(refresh_token)
            except MailRefusedError as exc:
                if exc.reason not in {"invalid_grant", "interaction_required"}:
                    raise
                if purpose is TokenPurpose.SEND:
                    await session.delete(token)
                    self._audit(session, account, "sending.permission_lost")
                else:
                    account.status = AccountStatus.NEEDS_REAUTH
                    self._audit(session, account, "mailbox.permission_lost")
                await session.commit()
                raise lost from exc
            self._fill(token, tokens, tokens.refresh_token or refresh_token)
            await session.commit()
            return tokens.access_token

    async def _permission_lost(self, account_id: uuid.UUID) -> None:
        async with self._database.session() as session:
            account = await AccountRepository(session).lock(account_id)
            account.status = AccountStatus.NEEDS_REAUTH
            self._audit(session, account, "mailbox.permission_lost")
            await session.commit()

    async def _try_imap(self, server: ImapServer, password: str) -> None:
        """Sign in once, so that a wrong password is known before anything is stored."""
        try:
            client = await ImapClient.open(server, password, self._connect_imap)
            try:
                await client.check()
            finally:
                await client.close()
        except PasswordRefusedError as exc:
            raise ConflictError(
                "The mail server refused the user name or password. Many providers want an app "
                "password here, not your normal one."
            ) from exc
        except CertificateError as exc:
            raise ConflictError(
                f"{server.host} has no valid certificate for this name, so the password was not "
                "sent. Check the server name."
            ) from exc
        except MailUnavailableError as exc:
            raise ConflictError(
                f"No answer from {server.host} on port {server.port}. Check the server name and "
                "the port."
            ) from exc

    @staticmethod
    async def _find(
        session: AsyncSession, account_id: uuid.UUID | None, user_id: uuid.UUID
    ) -> ConnectedAccount | None:
        if account_id is None:
            return None
        account = await AccountRepository(session).get(account_id, user_id)
        if account is None:
            raise NotFoundError("This mailbox is not here any more. Add it again.")
        return account

    def _address(self, account: ConnectedAccount | None) -> str:
        return account.external_account_id if account else self._settings.gmail_address

    def _oauth(self, account: ConnectedAccount | None) -> GoogleOAuth | MicrosoftOAuth:
        settings = self._settings
        if account is not None and account.client_id is not None:
            if account.provider == Provider.OUTLOOK:
                return MicrosoftOAuth(self._http, account.client_id, settings.outlook_redirect_uri)
            return GoogleOAuth(
                self._http,
                account.client_id,
                self._secret(account),
                settings.google_redirect_uri,
            )
        if account is not None and account.external_account_id != settings.gmail_address:
            raise MailboxNotAllowedError
        secret = settings.google_client_secret
        return GoogleOAuth(
            self._http,
            settings.google_client_id,
            secret.get_secret_value() if secret else "",
            settings.google_redirect_uri,
        )

    def _check_main_mailbox(self) -> None:
        settings = self._settings
        missing = [
            name
            for name, value in {
                "GMAIL_ADDRESS": settings.gmail_address,
                "GOOGLE_CLIENT_ID": settings.google_client_id,
                "GOOGLE_CLIENT_SECRET": settings.google_client_secret,
                "TOKEN_ENCRYPTION_KEYS": settings.token_encryption_keys,
            }.items()
            if not value
        ]
        if missing:
            raise ServiceUnavailableError(
                f"Gmail is not set up. Missing: {', '.join(missing)}. See docs/email-setup.md."
            )
        self._check_encryption()

    def _check_encryption(self) -> None:
        try:
            self._cipher()
        except EncryptionKeyError as exc:
            raise ServiceUnavailableError(str(exc)) from exc

    def _cipher(self) -> TokenCipher:
        keys = self._settings.token_encryption_keys
        return TokenCipher(keys.get_secret_value() if keys else "")

    def _secret(self, account: ConnectedAccount) -> str:
        if account.secret_enc is None or account.secret_key_version is None:
            raise NeedsReauthError
        purpose = f"{account.id}:secret"
        return self._cipher().decrypt(account.secret_enc, purpose, account.secret_key_version)

    def _decrypt(self, token: OAuthToken, field: str) -> str:
        value: bytes = getattr(token, f"{field}_enc")
        return self._cipher().decrypt(value, _label(token, field), token.key_version)

    def _fill(self, token: OAuthToken, tokens: Tokens, refresh_token: str) -> None:
        cipher = self._cipher()
        token.access_token_enc = cipher.encrypt(tokens.access_token, _label(token, "access_token"))
        token.refresh_token_enc = cipher.encrypt(refresh_token, _label(token, "refresh_token"))
        token.key_version = cipher.current_version
        token.scopes = tokens.scopes
        token.expires_at = tokens.expires_at

    @staticmethod
    def _audit(session: AsyncSession, account: ConnectedAccount, action: str) -> None:
        record_audit(
            session,
            user_id=account.user_id,
            actor=Actor.SYSTEM if action.endswith("permission_lost") else Actor.OWNER,
            action=action,
            entity_type="connected_account",
            entity_id=account.id,
            detail={"provider": account.provider},
        )


def _label(token: OAuthToken, field: str) -> str:
    """What the value is, bound into the encryption. The two kinds cannot be swapped."""
    kind = "send:" if token.purpose == TokenPurpose.SEND else ""
    return f"{token.connected_account_id}:{kind}{field}"


def _server(account: ConnectedAccount) -> ImapServer:
    if not (account.imap_host and account.imap_port and account.imap_username):
        raise NeedsReauthError
    return ImapServer(account.imap_host, account.imap_port, account.imap_username)
