import asyncio
import smtplib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.message import EmailMessage

import httpx

from app.core.config import settings

MAX_ATTEMPTS = 3
_channel_health: dict[str, dict[str, object]] = {
    name: {
        "configured": False,
        "attempts": 0,
        "deliveries": 0,
        "failures": 0,
        "last_success_at": None,
        "last_failure_at": None,
        "last_error": None,
    }
    for name in ("telegram", "webhook", "email")
}


def notification_status() -> dict[str, object]:
    configured = {
        "telegram": bool(settings.telegram_bot_token and settings.telegram_chat_id),
        "webhook": bool(settings.alert_webhook_url),
        "email": bool(
            settings.smtp_host
            and settings.smtp_username
            and settings.smtp_password
            and settings.alert_email_from
            and settings.alert_email_to
        ),
    }
    channels = {}
    for name, is_configured in configured.items():
        health = dict(_channel_health[name])
        health["configured"] = is_configured
        channels[name] = health
    return {**configured, "channels": channels}


async def _telegram(message: str) -> None:
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            url, json={"chat_id": settings.telegram_chat_id, "text": message}
        )
        response.raise_for_status()


async def _webhook(event: str, payload: dict[str, object]) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            settings.alert_webhook_url, json={"event": event, **payload}
        )
        response.raise_for_status()


def _email(subject: str, message: str) -> None:
    email = EmailMessage()
    email["Subject"] = subject
    email["From"] = settings.alert_email_from
    email["To"] = settings.alert_email_to
    email.set_content(message)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(email)


async def _deliver_with_retry(
    channel: str, factory: Callable[[], Awaitable[None]]
) -> None:
    """Retry transient alert failures with exponential backoff (1s, 2s)."""
    health = _channel_health[channel]
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        health["attempts"] = int(health["attempts"]) + 1
        try:
            await factory()
        except Exception as exc:  # noqa: BLE001 - recorded, then retried/reported
            last_error = exc
            if attempt + 1 < MAX_ATTEMPTS:
                await asyncio.sleep(2**attempt)
        else:
            health["deliveries"] = int(health["deliveries"]) + 1
            health["last_success_at"] = datetime.now(UTC).isoformat()
            health["last_error"] = None
            return
    health["failures"] = int(health["failures"]) + 1
    health["last_failure_at"] = datetime.now(UTC).isoformat()
    health["last_error"] = str(last_error)[:200] if last_error else "Delivery failed"
    if last_error is not None:
        raise last_error


async def send_alert(event: str, endpoint_name: str, detail: str) -> list[str]:
    """Deliver alerts independently so one failed channel cannot block the others."""
    message = f"PulseWatch {event.upper()}\n{endpoint_name}\n{detail}"
    status = notification_status()
    tasks: list[tuple[str, Awaitable[None]]] = []
    if status["telegram"]:
        tasks.append(("telegram", _deliver_with_retry("telegram", lambda: _telegram(message))))
    if status["webhook"]:
        tasks.append(
            (
                "webhook",
                _deliver_with_retry(
                    "webhook",
                    lambda: _webhook(
                        event, {"service": endpoint_name, "detail": detail}
                    ),
                ),
            )
        )
    if status["email"]:
        tasks.append(
            (
                "email",
                _deliver_with_retry(
                    "email",
                    lambda: asyncio.to_thread(
                        _email, f"PulseWatch: {event} — {endpoint_name}", message
                    ),
                ),
            )
        )
    if not tasks:
        return []
    results = await asyncio.gather(*(task for _, task in tasks), return_exceptions=True)
    return [
        name
        for (name, _), result in zip(tasks, results, strict=True)
        if isinstance(result, Exception)
    ]
