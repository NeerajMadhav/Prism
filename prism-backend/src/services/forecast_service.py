"""Spend forecast engine: complete days so far, plus their average for the rest of the month."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from src.services.freshness import Freshness
from src.utils.date_utils import current_month_start, days_elapsed_in_month, days_in_month, utc_now
from src.utils.logger import get_logger
from src.ws.ws_manager import emit_event

logger = get_logger(__name__)


@dataclass
class _Outlook:
    daily_avg: Decimal = Decimal(0)
    projected: Decimal = Decimal(0)
    days_with_data: int = 0


async def _outlook(
    conn: Any, org_id: UUID, freshness: Freshness, provider: str, month_start: date
) -> _Outlook | None:
    """Month-end spend of one provider, or None without any spend this month.

    Per account: the complete days as they are, then the daily average for every day after them.
    Costs already received for unfinished days are a minimum, never a reason to expect less. A
    disconnected account keeps what it spent and is not projected further.
    """
    ids, ends = freshness.cuts()
    rows = await conn.fetch(
        """
        SELECT c.account_id, ca.is_active, cut.day AS open_from,
          SUM(c.cost_usd) AS spent,
          COALESCE(SUM(c.cost_usd) FILTER (WHERE c.time < cut.day), 0) AS complete,
          COUNT(DISTINCT c.time) FILTER (WHERE c.time < cut.day) AS complete_days
        FROM cost_records c
        JOIN cloud_accounts ca ON ca.id = c.account_id
        JOIN unnest($4::uuid[], $5::date[]) AS cut(account_id, day) ON cut.account_id = c.account_id
        WHERE c.org_id = $1 AND c.provider = $2 AND c.time >= $3::date
        GROUP BY 1, 2, 3
        """,
        org_id,
        provider,
        month_start,
        ids,
        ends,
    )
    if not rows:
        return None
    result = _Outlook()
    for row in rows:
        spent, complete = Decimal(row["spent"]), Decimal(row["complete"])
        days = (row["open_from"] - month_start).days
        if not row["is_active"] or days <= 0:
            result.projected += spent
            continue
        average = complete / days
        result.daily_avg += average
        result.projected += complete + max(
            average * (days_in_month(month_start) - days), spent - complete
        )
        result.days_with_data = max(result.days_with_data, row["complete_days"])
    return result


class ForecastService:
    """Compute and persist org spend forecasts."""

    @staticmethod
    async def compute_for_org(conn: Any, org_id: UUID, provider: str | None = None) -> int:
        month_start = current_month_start()
        providers = (
            [provider]
            if provider
            else await conn.fetch(
                """
                SELECT DISTINCT provider FROM cloud_accounts
                WHERE org_id = $1 AND is_active = TRUE
                """,
                org_id,
            )
        )
        if provider is None:
            provider_rows = providers
            providers = [r["provider"] for r in provider_rows]

        freshness = await Freshness.load(conn, org_id)
        updated = 0
        for prov in providers:
            outlook = await _outlook(conn, org_id, freshness, prov, month_start)
            if outlook is None:
                continue
            daily_avg, days_with_data = outlook.daily_avg, outlook.days_with_data
            elapsed = days_elapsed_in_month()
            data_coverage = "sufficient" if days_with_data >= 3 else "insufficient"
            projected = None
            will_breach = False
            if data_coverage == "sufficient":
                projected = float(outlook.projected)
                cap_amount = await conn.fetchval(
                    """
                    SELECT cap_amount FROM budget_caps
                    WHERE org_id = $1 AND is_active = TRUE AND deleted_at IS NULL
                      AND scope = 'platform' AND scope_value = $2
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    org_id,
                    prov,
                )
                if cap_amount:
                    will_breach = Decimal(projected) > Decimal(cap_amount)
                await conn.execute(
                    """
                    INSERT INTO spend_forecasts (
                      org_id, provider, forecast_month, daily_avg, projected_total,
                      cap_amount, will_breach, days_elapsed, days_with_data,
                      data_coverage, computed_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,NOW())
                    ON CONFLICT (org_id, provider, forecast_month) DO UPDATE SET
                      daily_avg = EXCLUDED.daily_avg,
                      projected_total = EXCLUDED.projected_total,
                      cap_amount = EXCLUDED.cap_amount,
                      will_breach = EXCLUDED.will_breach,
                      days_elapsed = EXCLUDED.days_elapsed,
                      days_with_data = EXCLUDED.days_with_data,
                      data_coverage = EXCLUDED.data_coverage,
                      computed_at = NOW()
                    """,
                    org_id,
                    prov,
                    month_start,
                    float(daily_avg),
                    projected,
                    float(cap_amount) if cap_amount else None,
                    will_breach,
                    elapsed,
                    days_with_data,
                    data_coverage,
                )
            else:
                await conn.execute(
                    """
                    INSERT INTO spend_forecasts (
                      org_id, provider, forecast_month, daily_avg, projected_total,
                      will_breach, days_elapsed, days_with_data, data_coverage, computed_at
                    ) VALUES ($1,$2,$3,$4,NULL,FALSE,$5,$6,$7,NOW())
                    ON CONFLICT (org_id, provider, forecast_month) DO UPDATE SET
                      daily_avg = EXCLUDED.daily_avg,
                      projected_total = NULL,
                      will_breach = FALSE,
                      data_coverage = EXCLUDED.data_coverage,
                      days_elapsed = EXCLUDED.days_elapsed,
                      days_with_data = EXCLUDED.days_with_data,
                      computed_at = NOW()
                    """,
                    org_id,
                    prov,
                    month_start,
                    float(daily_avg),
                    elapsed,
                    days_with_data,
                    data_coverage,
                )

            await emit_event(
                str(org_id),
                "forecast.updated",
                {
                    "provider": prov,
                    "projected_total": projected,
                    "will_breach": will_breach,
                    "data_coverage": data_coverage,
                },
            )
            updated += 1
        return updated

    @staticmethod
    async def compute_forecast_accuracy(conn: Any, ref: date | None = None) -> int:
        today = ref or utc_now().date()
        if today.month == 1:
            last_month = date(today.year - 1, 12, 1)
        else:
            last_month = date(today.year, today.month - 1, 1)
        _, last_day = monthrange(last_month.year, last_month.month)
        month_end = date(last_month.year, last_month.month, last_day)

        rows = await conn.fetch(
            """
            SELECT id, org_id, provider, projected_total
            FROM spend_forecasts
            WHERE forecast_month = $1 AND actual_total IS NULL AND projected_total IS NOT NULL
            """,
            last_month,
        )
        updated = 0
        for row in rows:
            actual = await conn.fetchval(
                """
                SELECT COALESCE(SUM(cost_usd), 0)
                FROM cost_records
                WHERE org_id = $1 AND provider = $2
                  AND time::date >= $3 AND time::date <= $4
                """,
                row["org_id"],
                row["provider"],
                last_month,
                month_end,
            )
            projected = Decimal(row["projected_total"] or 0)
            actual_d = Decimal(actual or 0)
            if actual_d > 0 and projected > 0:
                variance = float((actual_d - projected) / projected * 100)
            else:
                variance = None
            await conn.execute(
                """
                UPDATE spend_forecasts
                SET actual_total = $2, variance_pct = $3
                WHERE id = $1
                """,
                row["id"],
                float(actual_d),
                variance,
            )
            updated += 1
        return updated
