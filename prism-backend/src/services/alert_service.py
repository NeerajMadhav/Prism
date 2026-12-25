"""Alert rules and delivery.

What: budget thresholds, forecast breaches, spend acceleration, sync failures, and expiring or
under-used commitments. Rules follow "Alert Types" in PRISM_PRODUCT_DOCUMENT.md.
How: rules run in one transaction under a per-org lock (two syncs finishing together must not
alert twice); delivery happens after commit so a slow webhook never holds the lock.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from html import escape
from typing import Any
from uuid import UUID

import asyncpg
import httpx

from src.config.database import get_pool
from src.config.settings import get_settings
from src.services.connectors.registry import provider_label
from src.services.email_service import EmailService
from src.services.freshness import Freshness
from src.services.webhook_service import OutboundWebhookService
from src.utils.date_utils import current_month_start, next_month_start
from src.utils.encrypt import aes_decrypt
from src.utils.logger import get_logger
from src.utils.validate_webhook_url import verify_dispatch_url
from src.ws.ws_manager import emit_event

logger = get_logger(__name__)

THRESHOLDS = (75, 90, 100, 125, 150)
ACCELERATION_PCT = 30
# Percentages on tiny spend are noise: ignore weekly rises below this many dollars.
ACCELERATION_MIN_USD = 10
COMMITMENT_EXPIRY_DAYS = (14, 30, 60)
COMMITMENT_MIN_UTILIZATION = 80


async def cap_spend(
    db: asyncpg.Connection, org_id: UUID, cap: asyncpg.Record, month: date | None = None
) -> float:
    """USD spend covered by a budget cap in one month (default: the current one)."""
    column = {
        "platform": "provider = $4",
        "service": "service = $4",
        "account": "account_id = $4::uuid",
    }[cap["scope"]]
    month = month or current_month_start()
    total = await db.fetchval(
        f"""
        SELECT COALESCE(SUM(cost_usd), 0) FROM cost_records
        WHERE org_id = $1 AND time >= $2::date AND time < $3::date AND {column}
        """,
        org_id,
        month,
        next_month_start(month),
        cap["scope_value"],
    )
    return float(total)


class AlertService:
    """Evaluate alert rules for an org and notify its channels."""

    def __init__(self) -> None:
        self.email = EmailService()
        self.webhooks = OutboundWebhookService()

    async def check_org(self, org_id: UUID) -> int:
        """Evaluate every rule; return how many new alerts were created."""
        async with get_pool().acquire() as db, db.transaction():
            await db.execute(
                "SELECT pg_advisory_xact_lock(hashtext('alerts:' || $1::text))", str(org_id)
            )
            fired = [
                *await self._cap_rules(db, org_id),
                *await self._acceleration_rule(db, org_id),
                *await self._commitment_rules(db, org_id),
            ]
        for alert in fired:
            await self._deliver(org_id, alert)
        return len(fired)

    async def _create(self, db: asyncpg.Connection, org_id: UUID, **fields: Any) -> Any:
        """Insert an alert; None when the monthly cap/threshold unique index already has it."""
        return await db.fetchrow(
            """
            INSERT INTO alerts (
              org_id, cap_id, type, scope, scope_value, severity, threshold_percent, message
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            ON CONFLICT DO NOTHING
            RETURNING *
            """,
            org_id,
            fields.get("cap_id"),
            fields["type"],
            fields.get("scope"),
            fields.get("scope_value"),
            fields["severity"],
            fields.get("threshold_percent"),
            fields["message"],
        )

    async def _cap_rules(self, db: asyncpg.Connection, org_id: UUID) -> list[Any]:
        settings = await db.fetchrow(
            "SELECT * FROM notification_settings WHERE org_id = $1", org_id
        )
        caps = await db.fetch(
            """
            SELECT bc.*, COALESCE(ca.display_name, bc.scope_value) AS label
            FROM budget_caps bc
            LEFT JOIN cloud_accounts ca
              ON bc.scope = 'account' AND ca.id::text = bc.scope_value AND ca.org_id = bc.org_id
            WHERE bc.org_id = $1 AND bc.is_active = TRUE AND bc.deleted_at IS NULL
            """,
            org_id,
        )
        fired: list[Any] = []
        for cap in caps:
            amount = float(cap["cap_amount"])
            if amount <= 0:
                continue
            spent = await cap_spend(db, org_id, cap)
            pct = spent / amount * 100
            crossed = [
                t
                for t in THRESHOLDS
                if pct >= t and (settings is None or settings[f"alert_threshold_{t}"])
            ]
            highest = await db.fetchval(
                """
                SELECT MAX(threshold_percent) FROM alerts
                WHERE cap_id = $1 AND type = 'cap_threshold'
                  AND triggered_at >= date_trunc('month', NOW())
                """,
                cap["id"],
            )
            # One alert for the highest new threshold, not one per step jumped over.
            if crossed and (highest is None or crossed[-1] > highest):
                threshold = crossed[-1]
                fired.append(
                    await self._create(
                        db,
                        org_id,
                        cap_id=cap["id"],
                        type="cap_threshold",
                        scope=cap["scope"],
                        scope_value=cap["label"],
                        severity="critical" if threshold >= 100 else "warning",
                        threshold_percent=threshold,
                        message=(
                            f"{cap['name']} is at {pct:.0f}% of its budget "
                            f"(${spent:,.2f} of ${amount:,.2f})"
                        ),
                    )
                )
            if pct < 100:
                fired.append(await self._forecast_breach(db, org_id, cap, amount))
        return [alert for alert in fired if alert is not None]

    async def _forecast_breach(
        self, db: asyncpg.Connection, org_id: UUID, cap: asyncpg.Record, amount: float
    ) -> Any:
        """Warn before a provider budget is exceeded, based on the stored forecast."""
        if cap["scope"] != "platform":
            return None
        projected = await db.fetchval(
            """
            SELECT projected_total FROM spend_forecasts
            WHERE org_id = $1 AND provider = $2 AND forecast_month = $3
              AND data_coverage = 'sufficient'
            """,
            org_id,
            cap["scope_value"],
            current_month_start(),
        )
        if projected is None or float(projected) <= amount:
            return None
        already = await db.fetchval(
            """
            SELECT 1 FROM alerts
            WHERE cap_id = $1 AND type = 'forecast_breach'
              AND (triggered_at > NOW() - INTERVAL '24 hours'
                   OR (acknowledged_at IS NULL AND triggered_at >= date_trunc('month', NOW())))
            """,
            cap["id"],
        )
        if already:
            return None
        return await self._create(
            db,
            org_id,
            cap_id=cap["id"],
            type="forecast_breach",
            scope=cap["scope"],
            scope_value=cap["label"],
            severity="warning",
            message=(
                f"{cap['name']} is on track to spend ${float(projected):,.2f} "
                f"this month, over its ${amount:,.2f} budget"
            ),
        )

    async def _acceleration_rule(self, db: asyncpg.Connection, org_id: UUID) -> list[Any]:
        """Week-over-week rise per provider, over each account's newest complete days."""
        ids, ends = (await Freshness.load(db, org_id)).cuts()
        rows = await db.fetch(
            """
            WITH latest AS (
              SELECT * FROM unnest($2::uuid[], $3::date[]) AS cut(account_id, day)
              WHERE day > CURRENT_DATE - 10
            )
            SELECT c.provider,
              SUM(c.cost_usd) FILTER (WHERE c.time >= l.day - 7 AND c.time < l.day) AS week,
              SUM(c.cost_usd) FILTER (WHERE c.time >= l.day - 14 AND c.time < l.day - 7) AS prior,
              COUNT(DISTINCT c.time) FILTER (WHERE c.time < l.day - 7) AS prior_days
            FROM cost_records c JOIN latest l ON l.account_id = c.account_id
            WHERE c.org_id = $1 AND c.time >= l.day - 14 AND c.time < l.day
            GROUP BY c.provider
            """,
            org_id,
            ids,
            ends,
        )
        fired: list[Any] = []
        for row in rows:
            week, prior = float(row["week"] or 0), float(row["prior"] or 0)
            if row["prior_days"] < 5 or prior <= 0 or week - prior < ACCELERATION_MIN_USD:
                continue
            rise = (week - prior) / prior * 100
            if rise <= ACCELERATION_PCT:
                continue
            if await self._recent(db, org_id, "spend_acceleration", row["provider"], days=7):
                continue
            fired.append(
                await self._create(
                    db,
                    org_id,
                    type="spend_acceleration",
                    scope="platform",
                    scope_value=row["provider"],
                    severity="warning",
                    message=(
                        f"{provider_label(row['provider'])} spend rose {rise:.0f}% in a week "
                        f"(${prior:,.2f} to ${week:,.2f})"
                    ),
                )
            )
        return fired

    async def _commitment_rules(self, db: asyncpg.Connection, org_id: UUID) -> list[Any]:
        rows = await db.fetch(
            """
            SELECT *, end_date - CURRENT_DATE AS days_left FROM commitment_records
            WHERE org_id = $1 AND status <> 'expired'
            """,
            org_id,
        )
        fired: list[Any] = []
        for row in rows:
            name = f"{row['commitment_type'].replace('_', ' ')} {row['arn_or_id'] or ''}".strip()
            left = row["days_left"]
            bucket = next(
                (d for d in COMMITMENT_EXPIRY_DAYS if left is not None and 0 <= left <= d), None
            )
            if bucket and not await self._recent(
                db, org_id, "commitment_expiry", name, days=90, scope=f"{bucket} days"
            ):
                fired.append(
                    await self._create(
                        db,
                        org_id,
                        type="commitment_expiry",
                        scope=f"{bucket} days",
                        scope_value=name,
                        severity="warning",
                        message=f"{provider_label(row['provider'])} {name} expires in {left} days",
                    )
                )
            used = row["utilization_pct"]
            if (
                used is not None
                and float(used) < COMMITMENT_MIN_UTILIZATION
                and not await self._recent(db, org_id, "unused_commitment", name, days=7)
            ):
                fired.append(
                    await self._create(
                        db,
                        org_id,
                        type="unused_commitment",
                        scope="commitment",
                        scope_value=name,
                        severity="warning",
                        message=f"{provider_label(row['provider'])} {name} is only {float(used):.0f}% used",
                    )
                )
        return fired

    async def _recent(
        self,
        db: asyncpg.Connection,
        org_id: UUID,
        alert_type: str,
        scope_value: str,
        *,
        days: int,
        scope: str | None = None,
    ) -> bool:
        found = await db.fetchval(
            """
            SELECT 1 FROM alerts
            WHERE org_id = $1 AND type = $2 AND scope_value = $3
              AND ($4::text IS NULL OR scope = $4) AND triggered_at > NOW() - $5::interval
            """,
            org_id,
            alert_type,
            scope_value,
            scope,
            timedelta(days=days),
        )
        return found is not None

    async def sync_failed(self, org_id: UUID, account: Any, error: str) -> None:
        """Alert after two failures in a row, then at most daily until a sync succeeds."""
        try:
            async with get_pool().acquire() as db:
                last_two = await db.fetch(
                    """
                    SELECT status FROM sync_logs WHERE account_id = $1
                    ORDER BY started_at DESC LIMIT 2
                    """,
                    account["id"],
                )
                if [r["status"] for r in last_two] != ["failed", "failed"]:
                    return
                if await self._recent(
                    db, org_id, "sync_failure", account["display_name"], days=1
                ):
                    return
                alert = await self._create(
                    db,
                    org_id,
                    type="sync_failure",
                    scope=str(account["id"]),
                    scope_value=account["display_name"],
                    severity="warning",
                    message=f"Sync keeps failing for {account['display_name']}: {error[:300]}",
                )
            await self._deliver(org_id, alert)
        except Exception:
            logger.exception("sync_failure_alert_failed", org_id=str(org_id))

    async def sync_recovered(self, org_id: UUID, account_id: UUID) -> None:
        """Close open sync-failure alerts once the account syncs again."""
        async with get_pool().acquire() as db:
            await db.execute(
                """
                UPDATE alerts SET acknowledged_at = NOW()
                WHERE org_id = $1 AND type = 'sync_failure' AND scope = $2
                  AND acknowledged_at IS NULL
                """,
                org_id,
                str(account_id),
            )

    async def _deliver(self, org_id: UUID, alert: Any) -> None:
        """Send to every configured channel and record which ones succeeded."""
        async with get_pool().acquire() as db:
            org_name = await db.fetchval("SELECT name FROM organizations WHERE id = $1", org_id)
            settings = await db.fetchrow(
                "SELECT * FROM notification_settings WHERE org_id = $1", org_id
            )
            hooks = await db.fetch(
                """
                SELECT url, signing_secret_enc FROM outbound_webhooks
                WHERE org_id = $1 AND is_active = TRUE AND 'alert.fired' = ANY(events)
                """,
                org_id,
            )
            mail = await self.email.for_org(db, org_id)
        link = f"{get_settings().frontend_url}/alerts"
        text = f"{alert['message']}\n{link}"

        async def _email() -> bool:
            recipients = list(settings["alert_emails"]) if settings else []
            if not recipients:
                return False
            return await asyncio.to_thread(
                mail.send_alert_email,
                recipients,
                org_name,
                alert["message"],
                f"<p>{escape(alert['message'])}</p><p><a href='{link}'>Open alerts in PRISM</a></p>",
                text,
            )

        async def _chat(url: str | None, body: dict[str, Any]) -> bool:
            if not url or not await asyncio.to_thread(verify_dispatch_url, url):
                return False
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
                resp = await client.post(url, json=body)
            return resp.is_success

        async def _webhooks() -> bool:
            payload = {
                "id": str(alert["id"]),
                "type": alert["type"],
                "message": alert["message"],
                "severity": alert["severity"],
                "threshold_percent": float(alert["threshold_percent"])
                if alert["threshold_percent"] is not None
                else None,
            }
            sent = [
                await self.webhooks.dispatch_alert_event(
                    hook["url"], aes_decrypt(hook["signing_secret_enc"]), payload, org_name
                )
                for hook in hooks
            ]
            return any(ok for ok, _ in sent)

        teams_url = settings["teams_webhook_url"] if settings else None
        slack_url = settings["slack_webhook_url"] if settings else None
        results = await asyncio.gather(
            _email(),
            _chat(
                teams_url,
                {"@type": "MessageCard", "summary": alert["message"], "text": text},
            ),
            _chat(slack_url, {"text": text}),
            _webhooks(),
            return_exceptions=True,
        )
        for channel, result in zip(("email", "teams", "slack", "webhook"), results, strict=True):
            if isinstance(result, BaseException):
                logger.warning("alert_channel_failed", channel=channel, error=str(result))
        sent = [result is True for result in results]
        async with get_pool().acquire() as db:
            await db.execute(
                """
                UPDATE alerts SET email_sent = $2, teams_sent = $3, slack_sent = $4,
                  webhook_sent = $5 WHERE id = $1
                """,
                alert["id"],
                *sent,
            )
        await emit_event(
            str(org_id),
            "alert.fired",
            {
                "id": str(alert["id"]),
                "type": alert["type"],
                "severity": alert["severity"],
                "message": alert["message"],
            },
        )
        logger.info(
            "alert_fired", org_id=str(org_id), type=alert["type"], channels_sent=sum(sent)
        )
