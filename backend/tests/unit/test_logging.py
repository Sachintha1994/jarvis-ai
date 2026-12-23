import json
import logging

import pytest

from app.core.logging import configure_logging, get_logger


def test_sensitive_fields_are_redacted_at_any_depth(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    get_logger("test").info(
        "event",
        password="p1",
        refresh_token_enc="p2",
        account={"access_token": "p3", "headers": [{"Authorization": "p4", "Set-Cookie": "p5"}]},
        body_text="p6",
        input_tokens=42,
        email_id="kept",
    )
    line = capsys.readouterr().out
    logged = json.loads(line)
    assert not [value for value in ("p1", "p2", "p3", "p4", "p5", "p6") if f'"{value}"' in line]
    assert logged["input_tokens"] == 42
    assert logged["email_id"] == "kept"


def test_library_logs_are_json_too(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("uvicorn.error").info("Started on %s", "port 8000")
    logged = json.loads(capsys.readouterr().out)
    assert logged["event"] == "Started on port 8000"
    assert logged["level"] == "info"


def test_messages_below_the_level_are_dropped(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("WARNING")
    get_logger("test").info("quiet")
    assert capsys.readouterr().out == ""


def test_loggers_that_print_full_urls_are_silent(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("uvicorn.access").info("GET /callback?code=private")
    logging.getLogger("httpx").info("GET https://example.com/?q=private")
    logging.getLogger("httpx2").info("GET https://example.com/?q=private")
    captured = capsys.readouterr()
    assert "private" not in captured.out + captured.err
