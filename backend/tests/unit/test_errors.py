import json
import uuid

import pytest
from fastapi import FastAPI
from pydantic import AwareDatetime, BaseModel

from app.core.config import Environment, Settings
from app.core.errors import NotFoundError
from app.core.logging import configure_logging
from app.main import create_app
from tests.conftest import running_client


class Payload(BaseModel):
    due_at: AwareDatetime


@pytest.fixture
def app(unreachable_settings: Settings) -> FastAPI:
    app = create_app(unreachable_settings)

    @app.get("/missing")
    async def missing() -> None:
        raise NotFoundError("Task not found")

    @app.get("/broken")
    async def broken() -> None:
        private_note = "mailbox contents"
        raise RuntimeError(f"secret detail about {len(private_note)} things")

    @app.post("/validated")
    async def validated(payload: Payload) -> None: ...

    return app


async def test_application_error_uses_the_documented_shape(app: FastAPI) -> None:
    async with running_client(app) as client:
        response = await client.get("/missing")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "code": "not_found",
        "detail": "Task not found",
        "request_id": response.headers["x-request-id"],
    }


async def test_unknown_route_and_wrong_method_use_the_same_shape(app: FastAPI) -> None:
    async with running_client(app) as client:
        unknown = await client.get("/nope")
        wrong_method = await client.delete("/missing")
    assert (unknown.status_code, unknown.json()["code"]) == (404, "not_found")
    assert (wrong_method.status_code, wrong_method.json()["code"]) == (405, "method_not_allowed")
    assert wrong_method.headers["allow"] == "GET"


async def test_validation_error_names_the_field_but_not_the_value(app: FastAPI) -> None:
    async with running_client(app) as client:
        response = await client.post("/validated", json={"due_at": "private-value"})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert "body.due_at" in response.json()["detail"]
    assert "private-value" not in response.text


async def test_unexpected_error_is_hidden_from_the_caller_but_logged(
    app: FastAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("INFO")  # Point the log handler at the stream capsys reads
    async with running_client(app) as client:
        response = await client.get("/broken")
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert "secret detail" not in response.text

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    logged = next(line for line in lines if line["event"] == "request_error")
    assert logged["request_id"] == response.headers["x-request-id"]
    assert logged["exception"][0]["exc_type"] == "RuntimeError"
    # Local variables must not reach the logs
    assert "mailbox contents" not in json.dumps(logged)


async def test_each_request_gets_its_own_id(app: FastAPI) -> None:
    async with running_client(app) as client:
        first = await client.get("/missing")
        second = await client.get("/missing", headers={"X-Request-ID": "chosen-by-caller"})
    ids = {first.headers["x-request-id"], second.headers["x-request-id"]}
    assert len(ids) == 2
    assert "chosen-by-caller" not in ids


async def test_api_documentation_is_off_in_production() -> None:
    settings = Settings(
        _env_file=None,
        app_env=Environment.PRODUCTION,
        debug=False,
        postgres_password="a-long-enough-password",
        app_origin="https://jarvis.example",
    )
    async with running_client(create_app(settings)) as client:
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404


async def test_every_private_route_needs_a_login(unreachable_settings: Settings) -> None:
    """Goes through all routes, so a new one that forgets the login fails here."""
    app = create_app(unreachable_settings)
    public = {"/api/v1/health", "/api/v1/ready", "/api/v1/health/live", "/api/v1/auth/login"}
    checked = 0
    async with running_client(app) as client:
        client.headers["Origin"] = unreachable_settings.app_origin
        for path, methods in app.openapi()["paths"].items():
            if path in public:
                continue
            for method in methods:
                url = path.replace("{email_id}", str(uuid.uuid4()))
                url = url.replace("{job_id}", str(uuid.uuid4()))
                url = url.replace("{approval_id}", str(uuid.uuid4()))
                assert (await client.request(method, url)).status_code == 401, (method, path)
                checked += 1
        assert (await client.get("/api/v1/gmail/callback")).status_code == 401
    assert checked >= 10
