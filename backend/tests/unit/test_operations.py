"""Watching the server, and copying backups off it."""

import os
import time
from pathlib import Path

import httpx2
import pytest

from app.operations import backup_is_fresh, copy_backups, find_problems, ping

URL = "https://storage.example/p/secret-key/o"


def web(status: int, seen: list[httpx2.Request]) -> httpx2.AsyncClient:
    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(status)

    return httpx2.AsyncClient(transport=httpx2.MockTransport(answer))


async def test_each_backup_is_copied_once(tmp_path: Path) -> None:
    (tmp_path / "jarvis-1.dump.gpg").write_bytes(b"one")
    (tmp_path / "jarvis-2.dump.gpg.part").write_bytes(b"unfinished")
    seen: list[httpx2.Request] = []
    async with web(500, seen) as http:
        assert not await copy_backups(http, URL, tmp_path)
    async with web(200, seen) as http:
        assert await copy_backups(http, URL, tmp_path)
        assert await copy_backups(http, URL, tmp_path)
    assert [str(request.url) for request in seen] == [f"{URL}/jarvis-1.dump.gpg"] * 2
    assert (seen[1].method, seen[1].content) == ("PUT", b"one")


async def test_an_old_or_missing_backup_is_noticed(tmp_path: Path) -> None:
    assert not await backup_is_fresh(tmp_path)
    file = tmp_path / "jarvis-1.dump.gpg"
    file.touch()
    assert await backup_is_fresh(tmp_path)
    day_and_a_half = time.time() - 36 * 3600
    os.utime(file, (day_and_a_half, day_and_a_half))
    assert not await backup_is_fresh(tmp_path)


async def test_a_broken_check_counts_as_a_problem_and_hides_its_text(
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def good() -> bool:
        return True

    async def bad() -> bool:
        return False

    async def broken() -> bool:
        raise OSError(URL)

    assert await find_problems({"a": good, "b": bad, "c": broken}) == ["b", "c"]
    assert "secret-key" not in capsys.readouterr().out


async def test_the_ping_says_if_something_is_wrong() -> None:
    seen: list[httpx2.Request] = []
    async with web(200, seen) as http:
        await ping(http, "https://ping.example/key", [])
        await ping(http, "https://ping.example/key", ["backup_old"])
    assert [request.url.path for request in seen] == ["/key", "/key/fail"]
    assert seen[1].content == b"backup_old"
