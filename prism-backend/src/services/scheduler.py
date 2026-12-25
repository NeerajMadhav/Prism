"""Scheduled work: syncs, daily refresh, monthly reports, cleanup.

What: `run_due_jobs()` runs whatever is due; `scheduler_loop()` calls it every minute inside
the API process, so nothing depends on Celery being installed.
Why it is safe with several API instances or Celery beat: each job claims a (name, period)
row in `job_runs` first, so only one process runs it per period.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from src.config.database import get_pool
from src.config.settings import get_settings
from src.services.audit_service import RETENTION_DAYS
from src.utils.date_utils import utc_now
from src.utils.logger import get_logger

logger = get_logger(__name__)

TICK_SECONDS = 60
MAX_ATTEMPTS = 3
SYNC_CONCURRENCY = 3

_workers_online = False


def celery_workers_online() -> bool:
    """Whether a Celery worker answered the last ping (refreshed every tick)."""
    return _workers_online


async def refresh_worker_status() -> None:
    """Ping Celery off the event loop. Any failure means no usable worker."""
    global _workers_online
    if not get_settings().celery_broker_url:
        _workers_online = False
        return
    from src.workers.celery_app import celery_app

    try:
        replies = await asyncio.wait_for(
            asyncio.to_thread(celery_app.control.ping, timeout=1.0), timeout=10
        )
        _workers_online = bool(replies)
    except Exception as exc:
        logger.debug("celery_ping_failed", error=str(exc))
        _workers_online = False


async def _claim(name: str, period: str) -> bool:
    """Take a job for this period; retry failed or abandoned runs a few times."""
    async with get_pool().acquire() as db:
        claimed = await db.fetchval(
            """
            INSERT INTO job_runs (name, period) VALUES ($1, $2)
            ON CONFLICT (name, period) DO UPDATE
              SET started_at = NOW(), finished_at = NULL, error = NULL,
                  attempts = job_runs.attempts + 1
              WHERE job_runs.attempts < $3
                AND (
                  (job_runs.error IS NOT NULL
                    AND job_runs.finished_at < NOW() - INTERVAL '10 minutes')
                  OR (job_runs.finished_at IS NULL
                    AND job_runs.started_at < NOW() - INTERVAL '2 hours')
                )
            RETURNING 1
            """,
            name,
            period,
            MAX_ATTEMPTS,
        )
    return claimed is not None


async def _run_job(name: str, period: str, job: Callable[[], Awaitable[None]]) -> None:
    if not await _claim(name, period):
        return
    logger.info("job_started", job=name, period=period)
    error: str | None = None
    try:
        await job()
    except Exception as exc:
        error = str(exc)[:500] or type(exc).__name__
        logger.exception("job_failed", job=name, period=period)
    async with get_pool().acquire() as db:
        await db.execute(
            "UPDATE job_runs SET finished_at = NOW(), error = $3 WHERE name = $1 AND period = $2",
            name,
            period,
            error,
        )


async def _org_ids() -> list[UUID]:
    async with get_pool().acquire() as db:
        rows = await db.fetch(
            "SELECT DISTINCT org_id FROM cloud_accounts WHERE is_active = TRUE"
        )
    return [row["org_id"] for row in rows]


async def _for_each_org(name: str, work: Callable[[UUID], Awaitable[object]]) -> None:
    """Run work for every org with accounts; one org failing must not block the others."""
    for org_id in await _org_ids():
        try:
            await work(org_id)
        except Exception:
            logger.exception("org_job_failed", job=name, org_id=str(org_id))


async def _sync_all() -> None:
    from src.workers.sync_worker import run_sync_inline, schedule_sync_or_inline

    async with get_pool().acquire() as db:
        accounts = await db.fetch(
            "SELECT id, org_id FROM cloud_accounts WHERE is_active = TRUE ORDER BY last_sync NULLS FIRST"
        )
    if celery_workers_online():
        for acct in accounts:
            schedule_sync_or_inline(account_id=acct["id"], org_id=acct["org_id"], backfill=False)
        return
    gate = asyncio.Semaphore(SYNC_CONCURRENCY)

    async def _one(account_id: UUID, org_id: UUID) -> None:
        async with gate:
            try:
                await run_sync_inline(account_id, org_id)
            except Exception:
                # Already logged, stored on the account and alerted by the sync itself.
                logger.warning("scheduled_sync_failed", account_id=str(account_id))

    await asyncio.gather(*(_one(a["id"], a["org_id"]) for a in accounts))


async def _daily_refresh() -> None:
    from src.services.commitment_service import CommitmentService
    from src.services.refresh import refresh_org

    async def _one(org_id: UUID) -> None:
        async with get_pool().acquire() as db:
            await CommitmentService.sync_for_org(db, org_id)
        await refresh_org(org_id, provider_advice=True)

    await _for_each_org("daily_refresh", _one)


async def _archive_reports() -> None:
    from src.services.report_service import ReportService, previous_month

    month = previous_month()

    async def _one(org_id: UUID) -> None:
        async with get_pool().acquire() as db:
            await ReportService.archive_month(db, org_id, month, refresh=True)

    await _for_each_org("archive_reports", _one)


async def _forecast_accuracy() -> None:
    from src.services.forecast_service import ForecastService

    async with get_pool().acquire() as db:
        await ForecastService.compute_forecast_accuracy(db)


async def _purge() -> None:
    async with get_pool().acquire() as db:
        await db.execute("DELETE FROM sync_logs WHERE started_at < NOW() - INTERVAL '90 days'")
        await db.execute(
            """
            DELETE FROM alerts
            WHERE triggered_at < NOW() - INTERVAL '180 days' AND acknowledged_at IS NOT NULL
            """
        )
        await db.execute(
            "DELETE FROM audit_log WHERE created_at < NOW() - make_interval(days => $1)",
            RETENTION_DAYS,
        )
        await db.execute("DELETE FROM job_runs WHERE started_at < NOW() - INTERVAL '90 days'")
        await db.execute("DELETE FROM app_kv WHERE expires_at < NOW()")
        await db.execute("DELETE FROM refresh_tokens WHERE expires_at < NOW() - INTERVAL '7 days'")


async def _release_stuck_syncs() -> None:
    """A crash mid-sync leaves 'running' behind, which would show a spinner forever."""
    async with get_pool().acquire() as db, db.transaction():
        await db.execute(
            """
            WITH stuck AS (
              UPDATE sync_logs
              SET status = 'failed', finished_at = NOW(), error = 'Sync was interrupted'
              WHERE status = 'running' AND started_at < NOW() - INTERVAL '1 hour'
              RETURNING account_id
            )
            UPDATE cloud_accounts
            SET last_sync_status = 'failed', last_sync_error = 'Sync was interrupted'
            WHERE id IN (SELECT account_id FROM stuck) AND last_sync_status = 'running'
            """
        )


async def run_due_jobs() -> None:
    """Run every job whose current period has not been handled yet."""
    from src.services.report_service import ReportService

    now = utc_now()
    day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
    await _release_stuck_syncs()
    slot = now.hour // get_settings().sync_interval_hours
    await _run_job("sync_accounts", f"{day}/{slot}", _sync_all)
    if now.hour >= 6:
        await _run_job("daily_refresh", day, _daily_refresh)
        # Providers restate the closed month for a few days; keep the stored report current.
        if now.day <= 7:
            await _run_job("archive_reports", day, _archive_reports)
        # Compare last month's forecast with actuals once the providers have closed the month.
        if now.day > 7:
            await _run_job("forecast_accuracy", month, _forecast_accuracy)
        await _run_job("purge", day, _purge)
    await ReportService.send_due()


async def scheduler_loop() -> None:
    """Run due jobs every minute until cancelled."""
    while True:
        try:
            await refresh_worker_status()
            await run_due_jobs()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduler_tick_failed")
        await asyncio.sleep(TICK_SECONDS)
