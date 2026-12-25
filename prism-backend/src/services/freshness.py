"""Which days of cost are complete, per connection.

Why: every provider publishes costs at its own speed. Adding a finished AWS day to a half-empty
Snowflake day makes spend look like it fell. So totals show everything received, while every
comparison, forecast and spike check uses complete days only, account by account.

How to find it: `DELAYS` holds each provider's documented delay, `complete_through` turns it into
a date, `Freshness` holds the dates of one organization, `compare` is the like-for-like query.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, timedelta
from typing import Any
from uuid import UUID

from src.utils.date_utils import current_month_start

_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Delay:
    """Days from a UTC day to the first date on which its costs can be trusted.

    `usual` is the normal case. `longest` is the documented worst case: after that, a day without
    costs really had none.
    """

    usual: int
    longest: int
    text: str


DELAYS: dict[str, Delay] = {
    # https://docs.aws.amazon.com/cost-management/latest/userguide/ce-what-is.html
    "aws": Delay(2, 3, "AWS updates costs about once a day. Amounts are estimates until the invoice."),
    # https://learn.microsoft.com/azure/cost-management-billing/costs/understand-cost-mgt-data
    "azure": Delay(
        2, 4, "Azure needs 8 to 24 hours, and up to 72 hours for pay-as-you-go subscriptions."
    ),
    # https://docs.cloud.google.com/billing/docs/how-to/export-data-bigquery (no guarantee)
    "gcp": Delay(2, 5, "Google Cloud usually needs a day, sometimes longer, and promises no limit."),
    # https://docs.oracle.com/en-us/iaas/Content/Billing/Concepts/costanalysisoverview.htm
    "oracle": Delay(3, 3, "Oracle Cloud can need up to 48 hours."),
    # https://docs.snowflake.com/en/sql-reference/organization-usage/usage_in_currency_daily
    "snowflake": Delay(4, 4, "Snowflake can need up to 72 hours, and adjusts days until month end."),
    # https://docs.databricks.com/gcp/en/admin/system-tables/billing
    "databricks": Delay(2, 2, "Databricks usually needs up to 12 hours."),
    # Both AI providers publish within minutes, so only the running day is open.
    "openai": Delay(1, 1, "OpenAI publishes costs within minutes. Today is still counting."),
    "anthropic": Delay(1, 1, "Anthropic publishes costs within minutes. Today is still counting."),
}
_UNKNOWN = Delay(2, 4, "Costs arrive with a delay.")


def delay_of(provider: str) -> Delay:
    return DELAYS.get(provider, _UNKNOWN)


def complete_through(provider: str, synced_on: date | None, newest: date | None) -> date | None:
    """Last complete day, given the UTC day of the last good sync and the newest day with costs."""
    if newest is None or synced_on is None:
        return newest
    delay = delay_of(provider)
    # The newest day may have only just begun to arrive, unless it is older than the worst case.
    arrived = min(synced_on - _DAY * delay.usual, newest - _DAY)
    return max(arrived, synced_on - _DAY * delay.longest)


@dataclass(frozen=True)
class AccountFreshness:
    account_id: UUID
    provider: str
    is_active: bool
    through: date


@dataclass(frozen=True)
class Freshness:
    accounts: list[AccountFreshness]

    @classmethod
    async def load(cls, db: Any, org_id: UUID) -> Freshness:
        rows = await db.fetch(
            """
            SELECT ca.id, ca.provider, ca.is_active, ca.last_sync, newest.day
            FROM cloud_accounts ca
            CROSS JOIN LATERAL (
              SELECT (MAX(time) AT TIME ZONE 'UTC')::date AS day FROM cost_records
              WHERE account_id = ca.id
            ) newest
            WHERE ca.org_id = $1
            """,
            org_id,
        )
        accounts = []
        for row in rows:
            synced_on = row["last_sync"].astimezone(UTC).date() if row["last_sync"] else None
            through = complete_through(row["provider"], synced_on, row["day"])
            if through is not None:
                accounts.append(
                    AccountFreshness(row["id"], row["provider"], row["is_active"], through)
                )
        return cls(accounts)

    def by_provider(
        self, provider: str | None = None, account_id: UUID | None = None
    ) -> dict[str, date]:
        """Complete-through day per provider: its slowest connected account decides."""
        found: dict[str, date] = {}
        for account in self.accounts:
            if not account.is_active:
                continue
            if provider not in (None, account.provider) or account_id not in (None, account.account_id):
                continue
            found[account.provider] = min(account.through, found.get(account.provider, account.through))
        return found

    def unfinished(self, end: date) -> dict[str, date]:
        """Providers still missing days before `end`, with the last day they completed."""
        return {p: day for p, day in self.by_provider().items() if day < end - _DAY}

    def cuts(self) -> tuple[list[UUID], list[date]]:
        """Per account, the first day that is not complete. For `unnest` in SQL."""
        return (
            [a.account_id for a in self.accounts],
            [a.through + _DAY for a in self.accounts],
        )

    def periods(self, start: date, end: date) -> tuple[list[UUID], list[date], list[date]]:
        """Per account: where to stop counting in [start, end) and in the month before.

        A finished month is compared with the whole month before; an unfinished one with the same
        number of days, because against the whole month growing spend would look like a saving.
        """
        before = current_month_start(start - _DAY)
        now_ends, prev_ends = [], []
        for account in self.accounts:
            stop = max(start, min(account.through + _DAY, end))
            now_ends.append(stop)
            prev_ends.append(start if stop == end else min(before + (stop - start), start))
        return [a.account_id for a in self.accounts], now_ends, prev_ends


async def compare(
    db: Any,
    org_id: UUID,
    freshness: Freshness,
    start: date,
    end: date,
    *,
    keys: str,
    column: str = "cost_usd",
    provider: str | None = None,
    account_id: UUID | None = None,
) -> list[Any]:
    """Spend of [start, end) per `keys`: `total`, plus `comparable` and `previous` over equal days.

    `keys` and `column` go into the SQL text, so callers pass constants, never user input.
    """
    return await db.fetch(
        f"""
        SELECT {keys},
          COALESCE(SUM({column}) FILTER (WHERE time >= $2::date), 0) AS total,
          COALESCE(SUM({column}) FILTER (WHERE time >= $2::date AND time < cut.now_end), 0)
            AS comparable,
          COALESCE(SUM({column}) FILTER (WHERE time < cut.prev_end), 0) AS previous,
          COUNT(*) FILTER (WHERE time >= $2::date) > 0 AS current
        FROM cost_records
        JOIN unnest($7::uuid[], $8::date[], $9::date[]) AS cut(account_id, now_end, prev_end)
          USING (account_id)
        WHERE org_id = $1 AND time >= $4::date AND time < $3::date
          AND ($5::text IS NULL OR provider = $5) AND ($6::uuid IS NULL OR account_id = $6)
        GROUP BY {keys} ORDER BY total DESC, {keys}
        """,
        org_id,
        start,
        end,
        current_month_start(start - _DAY),
        provider,
        account_id,
        *freshness.periods(start, end),
    )


def change_pct(now: float, before: float) -> float | None:
    return (now - before) / before * 100 if before > 0 else None
