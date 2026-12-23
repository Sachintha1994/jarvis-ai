from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.alerts import alert_from

COLOMBO = ZoneInfo("Asia/Colombo")


@pytest.mark.parametrize(
    ("due", "expected"),
    [
        ("2026-03-06T23:59", "2026-03-06T09:00"),  # a day without a clock time
        ("2026-03-06T16:00", "2026-03-06T14:00"),
        ("2026-03-06T11:00", "2026-03-06T09:00"),
        ("2026-03-06T10:59", "2026-03-05T18:00"),
        ("2026-03-06T00:30", "2026-03-05T18:00"),
    ],
)
def test_when_a_deadline_is_said(due: str, expected: str) -> None:
    moment = datetime.fromisoformat(due).replace(tzinfo=COLOMBO).astimezone(ZoneInfo("UTC"))
    assert alert_from(moment, COLOMBO) == datetime.fromisoformat(expected).replace(tzinfo=COLOMBO)
