"""Sync cloud account cost and resource data (Celery task and in-process variant).

Flow: claim the account -> fetch from the provider with no DB connection held -> convert to
USD -> replace the synced window in one transaction -> refresh everything derived from it.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import asyncpg

from src.config.database import get_pool
from src.services.connectors.registry import get_connector
from src.services.connectors.tags import normalize_tags
from src.services.freshness import complete_through
from src.services.fx_service import get_usd_rate
from src.types.models import ConnectorResult
from src.utils.cache import invalidate_dashboard_cache
from src.utils.date_utils import current_month_start, to_utc_day, utc_now
from src.utils.encrypt import aes_decrypt
from src.utils.logger import get_logger
from src.utils.retry import explain_http_error
from src.workers import run_async
from src.workers.celery_app import celery_app

logger = get_logger(__name__)

BACKFILL_DAYS = 395
# Providers restate a month for some days after it ends, so early in a month re-read the last one.
MONTH_CLOSE_DAYS = 7

# asyncio keeps only weak references to tasks; without this a sync can be collected mid-run.
_background: set[asyncio.Task[None]] = set()


@celery_app.task(name="prism-sync.sync_account")
def sync_account(account_id: str, org_id: str, backfill: bool = False) -> dict[str, object]:
    """Pull provider data for one cloud account."""
    return run_async(
        lambda: _sync_account_async(UUID(account_id), UUID(org_id), backfill, delivery="celery")
    )


async def run_sync_inline(
    account_id: UUID, org_id: UUID, backfill: bool = False
) -> dict[str, object]:
    """Run sync inside the API process (no Celery)."""
    return await _sync_account_async(account_id, org_id, backfill, delivery="inline")


def schedule_sync_or_inline(
    *,
    account_id: UUID,
    org_id: UUID,
    backfill: bool,
) -> tuple[str, str]:
    """Queue via Celery when a worker is online; otherwise start an in-process task.

    Returns (task_id, mode) where mode is 'queued' or 'inline'.
    """
    from src.services.scheduler import celery_workers_online

    # A broker with no worker accepts the task and never runs it, so check for a worker.
    if celery_workers_online():
        try:
            result = sync_account.apply_async(
                args=[str(account_id), str(org_id), backfill], ignore_result=True
            )
            return str(result.id), "queued"
        except Exception as exc:
            logger.warning(
                "sync_queue_unavailable_inline_fallback",
                account_id=str(account_id),
                org_id=str(org_id),
                error=str(exc),
            )

    async def _bg() -> None:
        try:
            await run_sync_inline(account_id, org_id, backfill)
        except Exception:
            logger.exception("inline_sync_failed", account_id=str(account_id), org_id=str(org_id))

    task = asyncio.get_running_loop().create_task(_bg())
    _background.add(task)
    task.add_done_callback(_background.discard)
    return f"inline:{account_id}", "inline"


def sync_window(
    account: Any, backfill: bool, today: date, *, last_month_open: bool = False
) -> date:
    """First day to fetch. The end is always today, inclusive.

    `last_month_open`: last month still has estimates, for example until AWS issues its invoice.
    """
    if backfill or account["last_sync"] is None:
        return today - timedelta(days=BACKFILL_DAYS)
    start = current_month_start(today)
    if today.day <= MONTH_CLOSE_DAYS or last_month_open:
        start = current_month_start(start - timedelta(days=1))
    # After an outage longer than the window, resume from the last month that has data.
    if account["data_as_of"] and account["data_as_of"] < start:
        start = current_month_start(account["data_as_of"])
    return start


async def _claim(account_id: UUID, org_id: UUID) -> tuple[Any, UUID] | None:
    """Mark the account running; None when it is gone or another sync already has it."""
    async with get_pool().acquire() as db, db.transaction():
        account = await db.fetchrow(
            """
            SELECT ca.*, o.currency AS org_currency, EXISTS (
              SELECT 1 FROM cost_records c
              WHERE c.account_id = ca.id AND c.is_estimate
                AND c.time >= date_trunc('month', NOW()) - INTERVAL '1 month'
                AND c.time < date_trunc('month', NOW())
            ) AS last_month_open
            FROM cloud_accounts ca JOIN organizations o ON o.id = ca.org_id
            WHERE ca.id = $1 AND ca.org_id = $2 AND ca.is_active = TRUE
            FOR UPDATE OF ca
            """,
            account_id,
            org_id,
        )
        if account is None:
            return None
        busy = await db.fetchval(
            """
            SELECT 1 FROM sync_logs
            WHERE account_id = $1 AND status = 'running' AND started_at > NOW() - INTERVAL '1 hour'
            """,
            account_id,
        )
        if busy:
            return None
        log_id = await db.fetchval(
            """
            INSERT INTO sync_logs (account_id, org_id, status) VALUES ($1, $2, 'running')
            RETURNING id
            """,
            account_id,
            org_id,
        )
        await db.execute(
            "UPDATE cloud_accounts SET last_sync_status = 'running' WHERE id = $1", account_id
        )
        return account, log_id


async def _to_usd_records(rows: list[ConnectorResult]) -> list[list[Any]]:
    """Convert to USD and merge rows sharing the unique key (day, service, region).

    Providers can return one key several times (for example per currency); without merging,
    the upsert would keep only the last one and lose spend.
    """
    rates = {cur: await get_usd_rate(cur) for cur in {row.currency for row in rows}}
    merged: dict[tuple[Any, str, str], list[Any]] = {}
    for row in rows:
        rate = rates[row.currency]
        key = (to_utc_day(row.time), row.service, row.region)
        costs = [row.cost_usd * rate, row.cost_unblended_usd * rate, row.cost_amortized_usd * rate]
        found = merged.get(key)
        if found is None:
            merged[key] = [
                *key,
                *costs,
                row.usage_quantity,
                row.usage_unit,
                normalize_tags(row.tags),
                row.is_estimate,
            ]
            continue
        for i, cost in enumerate(costs, start=3):
            found[i] += cost
        if row.usage_quantity is not None:
            found[6] = (found[6] or 0) + row.usage_quantity
        found[8].update(normalize_tags(row.tags))
        found[9] = found[9] or row.is_estimate
    return list(merged.values())


def _mark_estimates(provider: str, records: list[list[Any]], today: date) -> None:
    """Days this provider may still add to are estimates, even when it does not say so."""
    newest = max((r[0].date() for r in records), default=None)
    through = complete_through(provider, today, newest)
    for record in records:
        record[9] = record[9] or (through is not None and record[0].date() > through)


async def _store(
    db: asyncpg.Connection,
    account: Any,
    records: list[list[Any]],
    resources: list[dict[str, Any]],
    start: date,
    end_exclusive: date,
) -> None:
    """Replace the window's costs and refresh the inventory. Caller owns the transaction."""
    synced_at = utc_now()
    ids = (account["org_id"], account["id"], account["provider"])
    await db.executemany(
        """
        INSERT INTO cost_records (
          org_id, account_id, provider, time, service, region,
          cost_usd, cost_unblended_usd, cost_amortized_usd,
          usage_quantity, usage_unit, tags, is_estimate, synced_at
        )
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12::jsonb,$13,$14)
        ON CONFLICT (account_id, time, service, region) DO UPDATE SET
          cost_usd = EXCLUDED.cost_usd,
          cost_unblended_usd = EXCLUDED.cost_unblended_usd,
          cost_amortized_usd = EXCLUDED.cost_amortized_usd,
          usage_quantity = EXCLUDED.usage_quantity,
          usage_unit = EXCLUDED.usage_unit,
          tags = EXCLUDED.tags,
          is_estimate = EXCLUDED.is_estimate,
          synced_at = EXCLUDED.synced_at
        """,
        [(*ids, *r[:8], json.dumps(r[8]), r[9], synced_at) for r in records],
        timeout=600,
    )
    if records:
        # Drop rows the provider no longer reports. An empty response is more likely a
        # provider hiccup than a month going to zero, so it never deletes anything.
        await db.execute(
            """
            DELETE FROM cost_records
            WHERE account_id = $1 AND time >= $2 AND time < $3 AND synced_at IS DISTINCT FROM $4
            """,
            account["id"],
            to_utc_day(start),
            to_utc_day(end_exclusive),
            synced_at,
            timeout=600,
        )
    await db.executemany(
        """
        INSERT INTO resources (
          org_id, account_id, provider, resource_id, resource_type, name, region, tags,
          is_idle, idle_since, last_cost_usd, metadata
        )
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,CASE WHEN $9 THEN CURRENT_DATE END,$10,$11::jsonb)
        ON CONFLICT (account_id, resource_id) DO UPDATE SET
          name = EXCLUDED.name,
          region = EXCLUDED.region,
          tags = EXCLUDED.tags,
          is_idle = EXCLUDED.is_idle,
          idle_since = CASE WHEN EXCLUDED.is_idle
            THEN COALESCE(resources.idle_since, CURRENT_DATE) END,
          last_cost_usd = COALESCE(EXCLUDED.last_cost_usd, resources.last_cost_usd),
          metadata = EXCLUDED.metadata,
          last_seen = CURRENT_DATE
        """,
        [
            (
                *ids,
                res["resource_id"],
                res["resource_type"],
                res.get("name"),
                res.get("region"),
                json.dumps(res.get("tags", {})),
                bool(res.get("is_idle", False)),
                res.get("last_cost_usd"),
                json.dumps(res.get("metadata", {})),
            )
            for res in resources
        ],
        timeout=600,
    )
    # A week without being listed means deleted, not just one region failing once.
    await db.execute(
        "DELETE FROM resources WHERE account_id = $1 AND last_seen < CURRENT_DATE - 7",
        account["id"],
    )


async def _finish(
    account: Any, log_id: UUID, *, records: int = 0, data_as_of: date | None = None, error: str = ""
) -> None:
    """Record the outcome on the account and its sync log."""
    status = "failed" if error else "success"
    async with get_pool().acquire() as db, db.transaction():
        await db.execute(
            """
            UPDATE cloud_accounts
            SET last_sync_status = $2, last_sync_error = NULLIF($3, ''),
                last_sync = CASE WHEN $2 = 'success' THEN NOW() ELSE last_sync END,
                last_sync_records = CASE WHEN $2 = 'success' THEN $4 ELSE last_sync_records END,
                data_as_of = GREATEST(data_as_of, $5::date)
            WHERE id = $1
            """,
            account["id"],
            status,
            error,
            records,
            data_as_of,
        )
        await db.execute(
            """
            UPDATE sync_logs
            SET status = $2, finished_at = NOW(), records_synced = $3, error = NULLIF($4, '')
            WHERE id = $1
            """,
            log_id,
            status,
            None if error else records,
            error,
        )


async def _sync_account_async(
    account_id: UUID,
    org_id: UUID,
    backfill: bool,
    *,
    delivery: str = "celery",
) -> dict[str, object]:
    from src.services.alert_service import AlertService
    from src.services.refresh import refresh_org
    from src.ws.ws_manager import emit_event

    claimed = await _claim(account_id, org_id)
    if claimed is None:
        return {"status": "skipped"}
    account, log_id = claimed
    first_sync = account["last_sync"] is None
    started = utc_now()
    # UTC calendar days for every provider; the end is exclusive so today is included.
    end_exclusive = started.date() + timedelta(days=1)
    start = sync_window(
        account, backfill, started.date(), last_month_open=account["last_month_open"]
    )
    event: dict[str, Any] = {
        "provider": account["provider"],
        "account_id": str(account_id),
        "account_name": account["display_name"],
    }
    logger.info(
        "sync_started",
        account_id=str(account_id),
        org_id=str(org_id),
        provider=account["provider"],
        start=start.isoformat(),
        delivery=delivery,
    )
    await emit_event(str(org_id), "sync.started", event)
    try:
        connector = get_connector(
            account["provider"],
            aes_decrypt(account["credentials_enc"]),
            account["account_id"],
            default_currency=account["org_currency"],
        )
        records = await _to_usd_records(await connector.get_cost_and_usage(start, end_exclusive))
        try:
            resources = await connector.get_resources()
        except Exception as exc:
            # Inventory is secondary: a missing EC2 permission must not block cost data.
            logger.warning("resource_sync_failed", account_id=str(account_id), error=str(exc))
            resources = []
        _mark_estimates(account["provider"], records, started.date())
        async with get_pool().acquire() as db, db.transaction():
            await _store(db, account, records, resources, start, end_exclusive)
        data_as_of = max((r[0].date() for r in records), default=None)
        await _finish(account, log_id, records=len(records), data_as_of=data_as_of)
    except asyncio.CancelledError:
        # Server shutdown: free the account so the next start can sync it straight away.
        await asyncio.shield(_finish(account, log_id, error="Interrupted by a server restart"))
        raise
    except Exception as exc:
        message = explain_http_error(exc)[:500]
        await _finish(account, log_id, error=message)
        logger.exception("sync_failed", account_id=str(account_id), org_id=str(org_id))
        await AlertService().sync_failed(org_id, account, message)
        await emit_event(str(org_id), "sync.failed", {**event, "error": message})
        raise

    duration_ms = int((utc_now() - started).total_seconds() * 1000)
    logger.info(
        "sync_completed",
        account_id=str(account_id),
        org_id=str(org_id),
        provider=account["provider"],
        records=len(records),
        duration_ms=duration_ms,
    )
    await AlertService().sync_recovered(org_id, account_id)
    # Provider advice costs an API call each time: on connect here, then once a day by the scheduler.
    await refresh_org(org_id, provider_advice=first_sync)
    await invalidate_dashboard_cache(str(org_id))
    await emit_event(
        str(org_id),
        "sync.complete",
        {**event, "records": len(records), "duration_ms": duration_ms},
    )
    return {"status": "success", "records": len(records), "delivery": delivery}
