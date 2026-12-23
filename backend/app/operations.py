"""Watches a server and copies its backups to another place. Start: python -m app.operations

It reports codes such as `backup_old`, never content.
"""

import asyncio
import shutil
import ssl
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx2

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.database.session import Database
from app.repositories.accounts import AccountRepository

logger = get_logger(__name__)

ROUND_SECONDS = 300
API_URL = "http://api:8000/api/v1/ready"
WEB_SERVER = "web"
BACKUPS = Path("/backups")
PATTERN = "jarvis-*.dump.gpg"
MAX_BACKUP_AGE = timedelta(hours=26)
MIN_FREE_BYTES = 2 * 1024**3
MIN_CERTIFICATE_DAYS = 14
# A sync is due every 10 minutes
MAX_SYNC_DELAY = timedelta(hours=1)

type Check = Callable[[], Awaitable[bool]]


async def api_is_ready(http: httpx2.AsyncClient) -> bool:
    return (await http.get(API_URL)).is_success


async def worker_is_alive(database: Database) -> bool:
    async with database.session() as session:
        since = datetime.now(UTC) - MAX_SYNC_DELAY
        return await AccountRepository(session).overdue(since) == 0


async def certificate_is_good(name: str) -> bool:
    """Connects as a visitor would, so a wrong or expired certificate fails here."""
    _, writer = await asyncio.open_connection(
        WEB_SERVER, 443, ssl=ssl.create_default_context(), server_hostname=name
    )
    try:
        ends = ssl.cert_time_to_seconds(writer.get_extra_info("peercert")["notAfter"])
        return ends - time.time() > MIN_CERTIFICATE_DAYS * 86_400
    finally:
        writer.close()


def _backups(folder: Path) -> list[Path]:
    """The finished ones, the oldest first, because the name starts with the time."""
    return sorted(folder.glob(PATTERN))


async def backup_is_fresh(folder: Path) -> bool:
    newest = max((file.stat().st_mtime for file in _backups(folder)), default=0.0)
    return time.time() - newest < MAX_BACKUP_AGE.total_seconds()


async def disk_has_space(folder: Path) -> bool:
    return shutil.disk_usage(folder).free > MIN_FREE_BYTES


async def copy_backups(http: httpx2.AsyncClient, url: str, folder: Path) -> bool:
    """Send each backup once. An empty file beside it marks what was sent."""
    for file in _backups(folder):
        mark = file.with_name(f"{file.name}.copied")
        if mark.exists():
            continue
        content = await asyncio.to_thread(file.read_bytes)
        response = await http.put(
            f"{url.rstrip('/')}/{quote(file.name)}", content=content, timeout=300
        )
        if not response.is_success:
            logger.warning("backup_copy_refused", status=response.status_code)
            return False
        mark.touch()
        logger.info("backup_copied", file=file.name, size=len(content))
    return True


async def find_problems(checks: Mapping[str, Check]) -> list[str]:
    """The names of the checks that fail or break."""
    problems = []
    for name, check in checks.items():
        try:
            good = await check()
        except Exception as exc:
            # Only the type, because the text can hold an address with a key in it
            logger.warning("check_failed", check=name, error=type(exc).__name__)
            good = False
        if not good:
            problems.append(name)
    return problems


async def ping(http: httpx2.AsyncClient, url: str, problems: list[str]) -> None:
    address = url.rstrip("/") + ("/fail" if problems else "")
    try:
        await http.post(address, content=", ".join(problems))
    except httpx2.HTTPError as exc:
        logger.warning("ping_failed", error=type(exc).__name__)


async def one_round(settings: Settings, database: Database, http: httpx2.AsyncClient) -> list[str]:
    checks: dict[str, Check] = {
        "api_not_ready": lambda: api_is_ready(http),
        "worker_stands_still": lambda: worker_is_alive(database),
        "certificate_bad": lambda: certificate_is_good(urlsplit(settings.app_origin).netloc),
        "backup_old": lambda: backup_is_fresh(BACKUPS),
        "disk_almost_full": lambda: disk_has_space(BACKUPS),
    }
    if settings.backup_upload_url is not None:
        upload_url = settings.backup_upload_url.get_secret_value()
        checks["backup_not_copied"] = lambda: copy_backups(http, upload_url, BACKUPS)
    problems = await find_problems(checks)
    if problems:
        logger.error("problems_found", problems=problems)
    if settings.monitor_ping_url is not None:
        await ping(http, settings.monitor_ping_url.get_secret_value(), problems)
    return problems


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    database = Database(settings)
    try:
        async with httpx2.AsyncClient(timeout=20) as http:
            while True:
                await one_round(settings, database, http)
                await asyncio.sleep(ROUND_SECONDS)
    finally:
        await database.close()


if __name__ == "__main__":
    asyncio.run(main())
