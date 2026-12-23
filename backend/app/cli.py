"""Administration commands. Run with: python -m app.cli <command>"""

import argparse
import asyncio
import getpass
import sys
import uuid
from pathlib import Path

from app.agents.email.evaluation import evaluate
from app.agents.engine_check import workflow as engine_check
from app.agents.engine_check.prompts import SAMPLES
from app.core.config import Settings, get_settings
from app.core.crypto import generate_key
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.database.session import Database
from app.graph.checkpointer import set_up_checkpointer
from app.integrations.llm.download import download_model
from app.integrations.llm.factory import make_llm_client
from app.integrations.mail import open_mail_http
from app.models import User
from app.repositories.users import UserRepository
from app.services.auth import MIN_PASSWORD_LENGTH, AuthService
from app.services.jobs import enqueue
from app.services.mailboxes import Mailboxes


async def _owner(database: Database) -> User:
    async with database.session() as session:
        owner = await UserRepository(session).first()
    if owner is None:
        sys.exit("Create your account first: python -m app.cli create-owner --email <address>")
    return owner


async def queue_engine_check(settings: Settings, sample: str) -> uuid.UUID:
    database = Database(settings)
    try:
        owner = await _owner(database)
        async with database.session() as session:
            job_id = await enqueue(
                session, user_id=owner.id, kind=engine_check.NAME, payload={"sample": sample}
            )
            await session.commit()
            return job_id
    finally:
        await database.close()


async def set_password(settings: Settings, email: str | None, password: str) -> None:
    """Create the owner when an email is given, otherwise change the password."""
    database = Database(settings)
    try:
        async with database.session() as session:
            if email is None:
                await AuthService(session).change_password(password)
            else:
                await AuthService(session).create_owner(email, password)
    finally:
        await database.close()


async def disconnect_all(settings: Settings) -> bool:
    database = Database(settings)
    try:
        owner = await _owner(database)
        async with open_mail_http() as http:
            return await Mailboxes(database, settings, http).disconnect(owner.id)
    finally:
        await database.close()


def ask_password() -> str:
    password = getpass.getpass(f"Password, at least {MIN_PASSWORD_LENGTH} characters: ")
    if not MIN_PASSWORD_LENGTH <= len(password) <= 200:
        sys.exit(f"The password must have {MIN_PASSWORD_LENGTH} to 200 characters")
    if getpass.getpass("Again: ") != password:
        sys.exit("The passwords are different")
    return password


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup-checkpointer", help="create or upgrade LangGraph's tables")
    commands.add_parser("generate-key", help="print a new key for encrypting tokens and passwords")
    create = commands.add_parser("create-owner", help="create the one account")
    create.add_argument("--email", required=True)
    commands.add_parser("change-password", help="also logs out every browser")
    commands.add_parser(
        "disconnect-mail", help="disconnect every mailbox and delete its tokens and passwords"
    )
    download = commands.add_parser("download-model", help="fetch the free local model")
    download.add_argument("path", type=Path)
    commands.add_parser("evaluate-emails", help="measure email analysis on made-up emails")
    check = commands.add_parser("engine-check", help="queue a self-check on a made-up message")
    check.add_argument("--sample", choices=sorted(SAMPLES), default="urgent")
    arguments = parser.parse_args()

    if arguments.command == "generate-key":
        sys.stdout.write(f"TOKEN_ENCRYPTION_KEYS=1:{generate_key()}\n")
        return

    if arguments.command == "download-model":
        download_model(arguments.path)
        return

    settings = get_settings()
    configure_logging(settings.log_level)
    # psycopg cannot use the default event loop on Windows
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        try:
            match arguments.command:
                case "setup-checkpointer":
                    runner.run(set_up_checkpointer(settings))
                case "create-owner":
                    if "@" not in arguments.email:
                        sys.exit("That is not an email address")
                    runner.run(set_password(settings, arguments.email.strip(), ask_password()))
                    sys.stdout.write("Account created\n")
                case "change-password":
                    runner.run(set_password(settings, None, ask_password()))
                    sys.stdout.write("Password changed\n")
                case "disconnect-mail":
                    revoked = runner.run(disconnect_all(settings))
                    sys.stdout.write("Disconnected. The saved tokens and passwords are deleted.\n")
                    if not revoked:
                        sys.exit(
                            "Some providers did not confirm. Remove access yourself: Google at "
                            "https://myaccount.google.com/permissions, Microsoft at "
                            "https://account.live.com/consent/Manage, and app passwords in the "
                            "settings of the mailbox."
                        )
                case "evaluate-emails":
                    sys.stdout.write(runner.run(evaluate(make_llm_client(settings))))
                case "engine-check":
                    if settings.is_production:
                        sys.exit("engine-check is not available in production")
                    job_id = runner.run(queue_engine_check(settings, arguments.sample))
                    sys.stdout.write(f"{job_id}\n")
        except AppError as exc:
            sys.exit(exc.detail)


if __name__ == "__main__":
    main()
