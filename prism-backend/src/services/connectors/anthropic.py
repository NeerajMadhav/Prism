"""Anthropic (Claude) spend from the Usage and Cost Analytics API.

Reads daily cost by model for the whole organization. Needs an Admin API key, or a key with the
`read:analytics` scope. Reference:
https://platform.claude.com/docs/en/api/beta/organization/analytics/cost/list
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from src.services.connectors.base import Connector, cost_row, windows
from src.types.models import ConnectorResult
from src.utils.retry import with_retry

_URL = "https://api.anthropic.com/v1/organizations/analytics/cost"
_MAX_DAYS = 31
# The API refuses anything earlier than either of these.
_FIRST_DAY = date(2026, 1, 1)
_HISTORY_DAYS = 456


class CursorExpired(Exception):
    """The report was refreshed between pages, so paging must start again."""


class AnthropicConnector(Connector):
    def __init__(self, credentials: dict[str, Any], account_id: str) -> None:
        self.account_id = account_id
        self._headers = {
            "Authorization": f"Bearer {credentials['admin_key']}",
            "anthropic-version": "2026-10-21",
            "anthropic-beta": "analytics-usage-cost-2026-08-24",
        }

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        oldest = datetime.now(tz=UTC).date() - timedelta(days=_HISTORY_DAYS)
        rows: list[ConnectorResult] = []
        for start, end in windows(max(start_date, _FIRST_DAY, oldest), end_date, _MAX_DAYS):
            rows += await with_retry(lambda s=start, e=end: self._window(s, e))  # type: ignore[misc]
        return rows

    async def _window(self, start: date, end: date) -> list[ConnectorResult]:
        params: dict[str, Any] = {
            "starting_at": f"{start.isoformat()}T00:00:00Z",
            "ending_at": f"{end.isoformat()}T00:00:00Z",
            "time_bucket_width": "1d",
            "group_by[]": "model",
            "order_by": "time",
            "order": "asc",
            "limit": 1000,
        }
        rows: list[ConnectorResult] = []
        async with httpx.AsyncClient(timeout=60.0) as client:
            while True:
                resp = await client.get(_URL, params=params, headers=self._headers)
                if resp.status_code == 410:
                    raise CursorExpired("Anthropic refreshed the report while it was being read")
                resp.raise_for_status()
                self._check_organization(resp)
                page = resp.json()
                rows += [row for item in page.get("data") or [] if (row := _row(item))]
                if not page.get("has_more") or not page.get("next_page"):
                    return rows
                params["page"] = page["next_page"]

    def _check_organization(self, resp: httpx.Response) -> None:
        actual = resp.headers.get("anthropic-organization-id")
        if actual and actual.lower() != self.account_id.lower():
            raise ValueError("This key belongs to a different Anthropic organization")


def _row(item: dict[str, Any]) -> ConnectorResult | None:
    cost = item.get("cost") or {}
    # Amounts arrive as decimal strings in cents.
    dollars = float(cost.get("amount") or 0) / 100
    if dollars == 0:
        return None
    requests = cost.get("requests")
    return cost_row(
        date.fromisoformat(item["starting_at"][:10]),
        f"Claude {(item.get('group') or {}).get('model') or 'other'}".replace("Claude claude-", "Claude "),
        dollars,
        currency=str(cost.get("currency") or "USD"),
        quantity=float(requests) if requests is not None else None,
        unit="requests" if requests is not None else None,
    )
