from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, Endpoint
from app.services.audit import record_audit
from app.services.diagnostics import inspect_endpoint
from app.services.notifications import send_alert

SSL_ALERT_THRESHOLDS = (30, 14, 7, 1, 0)


def ssl_alert_threshold(days_remaining: int | None) -> int | None:
    """Return the tightest alert threshold crossed, or None when healthy."""
    if days_remaining is None:
        return None
    if days_remaining < 0:
        return 0
    crossed = [t for t in SSL_ALERT_THRESHOLDS if days_remaining <= t]
    return min(crossed) if crossed else None


async def scan_ssl_expiry(db: AsyncSession) -> int:
    """Daily proactive TLS expiry scan with 30/14/7/1/0-day alerts.

    Each threshold alerts once per endpoint per 20 hours (audit-log dedupe),
    so a daily Beat run never spams the same warning twice.
    """
    endpoints = (
        await db.scalars(
            select(Endpoint).where(
                Endpoint.is_active.is_(True),
                Endpoint.ssl_expiry_enabled.is_(True),
            )
        )
    ).all()
    sent = 0
    for endpoint in endpoints:
        if urlparse(endpoint.url).scheme != "https":
            continue
        try:
            info = await inspect_endpoint(endpoint.url)
        except (OSError, TimeoutError, ValueError):
            continue
        days = info.get("tls_days_remaining")
        threshold = ssl_alert_threshold(days if isinstance(days, int) else None)
        if threshold is None:
            continue
        marker = f"ssl-threshold-{threshold}"
        recent = await db.scalar(
            select(AuditLog.id)
            .where(
                AuditLog.action == "ssl.expiry_alert",
                AuditLog.resource_id == str(endpoint.id),
                AuditLog.detail == marker,
                AuditLog.created_at >= datetime.now(UTC) - timedelta(hours=20),
            )
            .limit(1)
        )
        if recent is not None:
            continue
        expires = info.get("tls_expires_at")
        detail = (
            f"TLS certificate for {info.get('hostname')} "
            + ("has expired" if isinstance(days, int) and days < 0 else f"expires in {days} day(s)")
            + (f" on {expires:%Y-%m-%d}" if isinstance(expires, datetime) else "")
            + ". Renew it before browsers block visitors."
        )
        await send_alert("ssl_expiry", endpoint.name, detail)
        await record_audit(db, "ssl.expiry_alert", "endpoint", endpoint.id, marker, actor="system")
        sent += 1
    if sent:
        await db.commit()
    return sent
