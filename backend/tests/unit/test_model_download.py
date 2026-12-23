import hashlib
from pathlib import Path

import httpx2
import pytest

from app.integrations.llm.download import WrongModelFileError, download_model

CONTENT = b"model" * 1000
SHA256 = hashlib.sha256(CONTENT).hexdigest()


def answer(request: httpx2.Request) -> httpx2.Response:
    if request.url.host == "auth.docker.io":
        return httpx2.Response(200, json={"token": "anonymous"})
    return httpx2.Response(200, content=CONTENT)


def refuse(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError("no download expected")


def test_a_good_file_is_downloaded_once(tmp_path: Path) -> None:
    path = tmp_path / "model.gguf"
    download_model(path, SHA256, httpx2.MockTransport(answer))
    assert path.read_bytes() == CONTENT
    download_model(path, SHA256, httpx2.MockTransport(refuse))


def test_a_wrong_file_is_not_kept(tmp_path: Path) -> None:
    path = tmp_path / "model.gguf"
    with pytest.raises(WrongModelFileError):
        download_model(path, "0" * 64, httpx2.MockTransport(answer))
    assert list(tmp_path.iterdir()) == []
