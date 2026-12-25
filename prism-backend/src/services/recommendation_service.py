"""Cost optimization recommendations.

Three sources, merged by a stable key so re-running updates instead of duplicating:
1. Provider advice (AWS Cost Explorer, Azure Advisor, Snowflake idle warehouses).
2. Inventory: resources flagged idle by a sync, such as unattached disks.
3. Spend patterns in cost_records, which work the same for every provider.
Findings that no longer apply are archived. Ones the user acted on are never reopened.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from src.services.connectors.registry import get_connector
from src.services.freshness import Freshness
from src.services.fx_service import get_usd_rate
from src.services.llm_service import LLMService
from src.utils.encrypt import aes_decrypt
from src.utils.logger import get_logger
from src.ws.ws_manager import emit_event

logger = get_logger(__name__)

SPIKE_PCT = 40
SPIKE_MIN_MONTHLY_USD = 50
STEADY_MIN_DAILY_USD = 10
# One-year commitments commonly save 20-40% on compute; the low end avoids overpromising.
COMMITMENT_DISCOUNT = 0.20

# What to buy, and which services count as steady compute, where a provider has no advice API.
_COMMITMENTS = {
    "azure": ("an Azure savings plan or reservations", r"virtual machines|app service"),
    "gcp": ("a committed use discount", r"compute engine|cloud run|kubernetes"),
    "oracle": ("Oracle annual universal credits", r"compute"),
    "databricks": ("a Databricks committed-use contract", r"jobs|sql|all purpose|dlt"),
    "snowflake": ("a Snowflake capacity contract", r"warehouse"),
}


class RecommendationService:
    """Generate, refresh and archive savings recommendations."""

    @staticmethod
    async def generate_for_org(conn: Any, org_id: UUID, *, provider_advice: bool = True) -> int:
        """Refresh recommendations; return how many are new."""
        found = [
            *await _idle_resources(conn, org_id),
            *await _spend_spikes(conn, org_id),
            *await _steady_compute(conn, org_id),
        ]
        refreshed = ["inventory", "spend"]
        if provider_advice:
            advice, sources = await _provider_advice(conn, org_id)
            found += advice
            refreshed += sources

        existing = {
            row["key"]: row
            for row in await conn.fetch(
                """
                SELECT DISTINCT ON (metadata->>'key') id, status, metadata->>'key' AS key
                FROM recommendations WHERE org_id = $1 AND metadata ? 'key'
                ORDER BY metadata->>'key', created_at DESC
                """,
                org_id,
            )
        }
        llm = await LLMService.for_org(conn, org_id)
        created = 0
        for item in found:
            current = existing.get(item["key"])
            # 'rejected' and 'implemented' are the user's decisions; leave them alone.
            if current and current["status"] in ("rejected", "implemented"):
                continue
            metadata = json.dumps(
                {"key": item["key"], "source": item["source"], "provider": item["provider"]}
            )
            if current:
                await conn.execute(
                    """
                    UPDATE recommendations
                    SET title = $2, savings_usd = $3, confidence = $4, metadata = $5::jsonb,
                        status = 'open', updated_at = NOW()
                    WHERE id = $1 AND (status = 'open' OR metadata->>'archived_by' = 'system')
                    """,
                    current["id"],
                    item["title"],
                    item["savings"],
                    item["confidence"],
                    metadata,
                )
                continue
            description = item["description"]
            if llm and llm.can_call():
                description = (
                    await llm.explain_recommendation(item["title"], description, item["savings"])
                    or description
                )
            await conn.execute(
                """
                INSERT INTO recommendations (
                  org_id, account_id, resource_id, type, title, description,
                  savings_usd, confidence, metadata
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb)
                """,
                org_id,
                item.get("account_id"),
                item.get("resource_uuid"),
                item["type"],
                item["title"],
                description,
                item["savings"],
                item["confidence"],
                metadata,
            )
            created += 1

        # Only archive within sources that answered this time: a provider outage or a run
        # without provider advice must not wipe valid findings.
        await conn.execute(
            """
            UPDATE recommendations
            SET status = 'archived', updated_at = NOW(),
                metadata = metadata || '{"archived_by": "system"}'::jsonb
            WHERE org_id = $1 AND status = 'open'
              AND metadata->>'source' = ANY($2::text[]) AND NOT (metadata->>'key' = ANY($3::text[]))
            """,
            org_id,
            refreshed,
            [item["key"] for item in found],
        )
        if created:
            top = await conn.fetchval(
                """
                SELECT COALESCE(MAX(savings_usd), 0) FROM recommendations
                WHERE org_id = $1 AND status = 'open'
                """,
                org_id,
            )
            await emit_event(
                str(org_id), "recommendation.new", {"count": created, "top_savings": float(top)}
            )
        return created


async def _provider_advice(conn: Any, org_id: UUID) -> tuple[list[dict[str, Any]], list[str]]:
    """Ask each connected provider. Returns findings and the sources that answered."""
    accounts = await conn.fetch(
        """
        SELECT ca.*, o.currency AS org_currency
        FROM cloud_accounts ca JOIN organizations o ON o.id = ca.org_id
        WHERE ca.org_id = $1 AND ca.is_active = TRUE
        """,
        org_id,
    )
    found: list[dict[str, Any]] = []
    sources: list[str] = []
    for account in accounts:
        try:
            connector = get_connector(
                account["provider"],
                aes_decrypt(account["credentials_enc"]),
                account["account_id"],
                default_currency=account["org_currency"],
            )
            items = await connector.get_recommendations()
            for item in items:
                rate = await get_usd_rate(item.get("currency", "USD"))
                resource_uuid = None
                if item.get("resource_id"):
                    resource_uuid = await conn.fetchval(
                        "SELECT id FROM resources WHERE account_id = $1 AND resource_id = $2",
                        account["id"],
                        item["resource_id"],
                    )
                found.append(
                    {
                        **item,
                        "key": f"{account['id']}:{item['key']}",
                        "savings": item["savings"] * rate,
                        "source": f"account:{account['id']}",
                        "provider": account["provider"],
                        "account_id": account["id"],
                        "resource_uuid": resource_uuid,
                    }
                )
            sources.append(f"account:{account['id']}")
        except Exception as exc:
            logger.warning(
                "provider_advice_unavailable",
                account_id=str(account["id"]),
                provider=account["provider"],
                error=str(exc),
            )
    return found, sources


async def _idle_resources(conn: Any, org_id: UUID) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT r.*, ca.display_name FROM resources r
        JOIN cloud_accounts ca ON ca.id = r.account_id AND ca.is_active = TRUE
        WHERE r.org_id = $1 AND r.is_idle = TRUE
        ORDER BY r.last_cost_usd DESC NULLS LAST LIMIT 100
        """,
        org_id,
    )
    return [
        {
            "key": f"idle:{row['account_id']}:{row['resource_id']}",
            "source": "inventory",
            "provider": row["provider"],
            "account_id": row["account_id"],
            "resource_uuid": row["id"],
            "type": "idle_resource",
            "title": f"Remove unused {row['resource_type']} {row['name'] or row['resource_id']}",
            "description": (
                f"{row['resource_id']} in {row['region'] or 'unknown region'} "
                f"({row['display_name']}) is not in use but still billed. Back it up if needed, "
                "then delete it. The saving is estimated from list prices."
            ),
            "savings": float(row["last_cost_usd"] or 0),
            "confidence": "medium",
        }
        for row in rows
    ]


async def _spend_spikes(conn: Any, org_id: UUID) -> list[dict[str, Any]]:
    """Services whose last full week cost far more than their usual week."""
    ids, ends = (await Freshness.load(conn, org_id)).cuts()
    rows = await conn.fetch(
        """
        WITH latest AS (
          SELECT * FROM unnest($2::uuid[], $3::date[]) AS cut(account_id, day)
          WHERE day > CURRENT_DATE - 10
        )
        SELECT c.account_id, c.provider, c.service, ca.display_name,
          SUM(c.cost_usd) FILTER (WHERE c.time >= l.day - 7) / 7 AS recent,
          SUM(c.cost_usd) FILTER (WHERE c.time < l.day - 7) / 28 AS usual
        FROM cost_records c
        JOIN latest l ON l.account_id = c.account_id
        JOIN cloud_accounts ca ON ca.id = c.account_id AND ca.is_active = TRUE
        WHERE c.org_id = $1 AND c.time >= l.day - 35 AND c.time < l.day
        GROUP BY 1, 2, 3, 4
        HAVING COUNT(DISTINCT c.time) FILTER (WHERE c.time < l.day - 7) >= 20
        """,
        org_id,
        ids,
        ends,
    )
    found = []
    for row in rows:
        recent, usual = float(row["recent"] or 0), float(row["usual"] or 0)
        extra_monthly = (recent - usual) * 30
        if usual <= 0 or extra_monthly < SPIKE_MIN_MONTHLY_USD:
            continue
        rise = (recent - usual) / usual * 100
        if rise < SPIKE_PCT:
            continue
        found.append(
            {
                "key": f"spike:{row['account_id']}:{row['service']}",
                "source": "spend",
                "provider": row["provider"],
                "account_id": row["account_id"],
                "type": "cost_spike",
                "title": f"Investigate the {rise:.0f}% rise in {row['service']}",
                "description": (
                    f"{row['service']} in {row['display_name']} averaged ${recent:,.2f} a day last "
                    f"week, against ${usual:,.2f} a day over the four weeks before. The saving "
                    "shown is what returning to the usual level would recover each month."
                ),
                "savings": extra_monthly,
                "confidence": "medium",
            }
        )
    return found


async def _steady_compute(conn: Any, org_id: UUID) -> list[dict[str, Any]]:
    """Compute that never drops low for a month is a candidate for a commitment."""
    ids, ends = (await Freshness.load(conn, org_id)).cuts()
    found = []
    for provider, (product, pattern) in _COMMITMENTS.items():
        rows = await conn.fetch(
            """
            WITH daily AS (
              SELECT c.account_id, ca.display_name, c.time, SUM(c.cost_usd) AS usd
              FROM cost_records c
              JOIN cloud_accounts ca ON ca.id = c.account_id AND ca.is_active = TRUE
              JOIN unnest($4::uuid[], $5::date[]) AS cut(account_id, day)
                ON cut.account_id = c.account_id AND cut.day > CURRENT_DATE - 10
              WHERE c.org_id = $1 AND c.provider = $2 AND c.service ~* $3
                AND c.time >= cut.day - 30 AND c.time < cut.day
              GROUP BY 1, 2, 3
            )
            SELECT account_id, display_name, MIN(usd) AS floor, AVG(usd) AS average
            FROM daily GROUP BY 1, 2 HAVING COUNT(*) >= 28
            """,
            org_id,
            provider,
            pattern,
            ids,
            ends,
        )
        for row in rows:
            floor, average = float(row["floor"]), float(row["average"])
            if floor < STEADY_MIN_DAILY_USD or floor / average < 0.6:
                continue
            found.append(
                {
                    "key": f"steady:{row['account_id']}",
                    "source": "spend",
                    "provider": provider,
                    "account_id": row["account_id"],
                    "type": "commitment",
                    "title": f"Cover steady compute in {row['display_name']} with {product}",
                    "description": (
                        f"Compute never fell below ${floor:,.2f} a day in the last 30 days. "
                        f"Committing to that baseline typically saves about "
                        f"{COMMITMENT_DISCOUNT:.0%}. Check for commitments you already have, and "
                        "that the workload will stay."
                    ),
                    "savings": floor * 30 * COMMITMENT_DISCOUNT,
                    "confidence": "low",
                }
            )
    return found
