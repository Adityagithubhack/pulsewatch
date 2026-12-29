import asyncio

import pytest
from pydantic import ValidationError

from app.core.config import normalize_database_url
from app.schemas import EndpointCreate
from app.services import monitor
from app.services.monitor import keyword_matches, probe_port
from app.services.notifications import format_alert_message
from app.services.url_safety import validate_monitor_host


def test_keyword_exists_and_not_exists() -> None:
    assert keyword_matches("Welcome home", "welcome", "exists")
    assert not keyword_matches("Welcome home", "error", "exists")
    assert keyword_matches("Welcome home", "error", "not_exists")
    assert not keyword_matches("Fatal error", "error", "not_exists")


def test_keyword_monitor_requires_keyword() -> None:
    with pytest.raises(ValidationError):
        EndpointCreate(name="Site", monitor_type="keyword", url="https://example.com")


def test_port_monitor_requires_port_and_normalizes_host() -> None:
    with pytest.raises(ValidationError):
        EndpointCreate(name="DB", monitor_type="port", url="example.com")
    endpoint = EndpointCreate(
        name="DB", monitor_type="port", url="https://example.com/path", target_port=5432
    )
    assert endpoint.url == "example.com"


def test_ping_monitor_rejects_private_host() -> None:
    with pytest.raises(ValidationError):
        EndpointCreate(name="Home", monitor_type="ping", url="192.168.1.1")
    assert validate_monitor_host("Example.COM") == "example.com"


def test_port_probe_connects(monkeypatch) -> None:
    async def fake_resolve(hostname, port):
        return ["127.0.0.1"]

    monkeypatch.setattr(monitor, "resolve_public_addresses", fake_resolve)

    async def run():
        server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            return await probe_port("example.com", port, 5)
        finally:
            server.close()

    result = asyncio.run(run())
    assert result.is_up
    assert result.latency_ms is not None


def test_telegram_message_is_rich_and_escaped() -> None:
    message = format_alert_message(
        "incident", "My <API>", "Expected 200, received 503",
        target="https://example.com", monitor_type="http",
    )
    assert "🔴" in message
    assert "My &lt;API&gt;" in message
    assert "HTTP · <code>https://example.com</code>" in message


def test_neon_database_url_normalized() -> None:
    url, use_ssl = normalize_database_url(
        "postgresql://user:pass@ep-x.neon.tech/db?sslmode=require&channel_binding=require"
    )
    assert url.startswith("postgresql+asyncpg://")
    assert "sslmode" not in url
    assert use_ssl
