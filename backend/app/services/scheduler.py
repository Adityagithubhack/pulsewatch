"""Embedded scheduler for free single-service hosting (no Celery/Redis needed).

Enabled with EMBEDDED_SCHEDULER=true. The API process itself runs due checks
every 30 seconds and the SSL expiry scan once a day. For larger deployments
keep using the Celery worker + beat services instead.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import CheckResult, Endpoint
from app.services.checks import execute_check
from app.services.ssl_alerts import scan_ssl_expiry

logger = logging.getLogger("pulsewatch.scheduler")


async def run_due_checks() -> int:
    now = datetime.now(UTC)
    checked = 0
    async with SessionLocal() as db:
        endpoints = (
            await db.scalars(select(Endpoint).where(Endpoint.is_active.is_(True)))
        ).all()
        for endpoint in endpoints:
            latest = await db.scalar(
                select(CheckResult)
                .where(CheckResult.endpoint_id == endpoint.id)
                .order_by(CheckResult.checked_at.desc())
                .limit(1)
            )
            due = latest is None or (
                now - latest.checked_at
            ).total_seconds() >= endpoint.interval_seconds
            if due:
                try:
                    await execute_check(db, endpoint)
                    checked += 1
                except Exception:  # noqa: BLE001 - keep the loop alive
                    logger.exception("Embedded check failed for %s", endpoint.name)
                    await db.rollback()
    return checked


async def scheduler_loop() -> None:
    next_ssl_scan = datetime.now(UTC)
    while True:
        try:
            await run_due_checks()
            if datetime.now(UTC) >= next_ssl_scan:
                async with SessionLocal() as db:
                    await scan_ssl_expiry(db)
                next_ssl_scan = datetime.now(UTC) + timedelta(days=1)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - scheduler must survive bad rounds
            logger.exception("Embedded scheduler round failed")
        await asyncio.sleep(30)
