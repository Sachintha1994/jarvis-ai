import time

from app.core.config import Settings
from app.main import create_app
from tests.conftest import running_client


async def test_health_is_503_when_the_database_is_down(unreachable_settings: Settings) -> None:
    async with running_client(create_app(unreachable_settings)) as client:
        started = time.monotonic()
        response = await client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}
    assert time.monotonic() - started < 5


async def test_live_does_not_need_the_database(unreachable_settings: Settings) -> None:
    async with running_client(create_app(unreachable_settings)) as client:
        response = await client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
