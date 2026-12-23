"""Fetches the free local model from Docker's public model library."""

import hashlib
from pathlib import Path

import httpx2

from app.core.logging import get_logger

logger = get_logger(__name__)

# Gemma 4 E4B, 4-bit. The digest is checked, so the file cannot be swapped for another.
REPOSITORY = "ai/gemma4"
SHA256 = "85a896a047553e842f25297ee5b031d64ff30147d9c4af17b1e4b394cd1fab87"
CHUNK_BYTES = 1024 * 1024


class WrongModelFileError(Exception):
    pass


def download_model(
    path: Path, sha256: str = SHA256, transport: httpx2.BaseTransport | None = None
) -> None:
    """Does nothing when the right file is already there."""
    marker = path.with_suffix(".sha256")
    if path.exists() and marker.exists() and marker.read_text() == sha256:
        return
    partial = path.with_suffix(".partial")
    digest = hashlib.sha256()
    with httpx2.Client(transport=transport, timeout=60, follow_redirects=True) as http:
        login = http.get(
            "https://auth.docker.io/token",
            params={
                "service": "registry.docker.io",
                "scope": f"repository:{REPOSITORY}:pull",
            },
        )
        login.raise_for_status()
        url = f"https://registry-1.docker.io/v2/{REPOSITORY}/blobs/sha256:{sha256}"
        headers = {"Authorization": f"Bearer {login.json()['token']}"}
        with http.stream("GET", url, headers=headers) as response, partial.open("wb") as file:
            response.raise_for_status()
            logger.info("model_download_started", bytes=response.headers.get("content-length"))
            for chunk in response.iter_bytes(CHUNK_BYTES):
                digest.update(chunk)
                file.write(chunk)
    if digest.hexdigest() != sha256:
        partial.unlink()
        raise WrongModelFileError("The downloaded model does not have the expected checksum")
    partial.replace(path)
    marker.write_text(sha256)
    logger.info("model_download_finished")
