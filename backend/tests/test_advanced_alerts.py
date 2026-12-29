import asyncio

import pytest

from app.services import notifications
from app.services.ssl_alerts import ssl_alert_threshold


@pytest.mark.parametrize(
    ("days", "expected"),
    [(90, None), (31, None), (30, 30), (20, 30), (14, 14), (7, 7), (3, 7), (1, 1), (0, 0), (-2, 0), (None, None)],
)
def test_ssl_alert_thresholds(days, expected):
    assert ssl_alert_threshold(days) == expected


def test_alert_retry_recovers_and_records_health(monkeypatch):
    calls = {"count": 0}

    async def flaky():
        calls["count"] += 1
        if calls["count"] < 3:
            raise RuntimeError("temporary failure")

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    before = dict(notifications._channel_health["webhook"])
    asyncio.run(notifications._deliver_with_retry("webhook", flaky))
    health = notifications._channel_health["webhook"]
    assert calls["count"] == 3
    assert health["attempts"] == before["attempts"] + 3
    assert health["deliveries"] == before["deliveries"] + 1
    assert health["last_success_at"] is not None
    assert health["last_error"] is None


def test_alert_retry_gives_up_after_three_attempts(monkeypatch):
    async def always_fail():
        raise RuntimeError("channel down")

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    with pytest.raises(RuntimeError, match="channel down"):
        asyncio.run(notifications._deliver_with_retry("telegram", always_fail))
    health = notifications._channel_health["telegram"]
    assert health["failures"] >= 1
    assert health["last_error"] == "channel down"
