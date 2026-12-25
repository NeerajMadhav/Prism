"""OpenAI spend from the organization Costs API.

Needs an admin key with read access to usage; a normal project key is refused. Reference:
https://developers.openai.com/api/reference (Administration > Usage > Costs).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

import httpx

from src.services.connectors.base import Connector, cost_row, windows
from src.types.models import ConnectorResult
from src.utils.retry import with_retry

_URL = "https://api.openai.com/v1/organization/costs"
_MAX_DAYS = 180


class OpenAIConnector(Connector):
    def __init__(self, credentials: dict[str, Any], account_id: str) -> None:
        self.account_id = account_id
        self._headers = {
            "Authorization": f"Bearer {credentials['admin_key']}",
            # Makes a key from another organization fail instead of mixing two bills.
            "OpenAI-Organization": credentials["organization_id"],
        }

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        rows: list[ConnectorResult] = []
        for start, end in windows(start_date, end_date, _MAX_DAYS):
            rows += await self._window(start, end)
        return rows

    async def _window(self, start: date, end: date) -> list[ConnectorResult]:
        params: dict[str, Any] = {
            "start_time": _unix(start),
            "end_time": _unix(end),
            "bucket_width": "1d",
            "group_by": "line_item",
            "limit": _MAX_DAYS,
        }
        rows: list[ConnectorResult] = []
        async with httpx.AsyncClient(timeout=60.0) as client:
            while True:

                async def fetch() -> dict[str, Any]:
                    resp = await client.get(_URL, params=params, headers=self._headers)
                    resp.raise_for_status()
                    return resp.json()

                page = await with_retry(fetch)
                for bucket in page.get("data") or []:
                    day = datetime.fromtimestamp(bucket["start_time"], tz=UTC).date()
                    rows += [row for item in bucket.get("results") or [] if (row := _row(day, item))]
                if not page.get("has_more") or not page.get("next_page"):
                    return rows
                params["page"] = page["next_page"]


def _unix(day: date) -> int:
    return int(datetime.combine(day, time(), tzinfo=UTC).timestamp())


def _row(day: date, item: dict[str, Any]) -> ConnectorResult | None:
    amount = item.get("amount") or {}
    value = float(amount.get("value") or 0)
    if value == 0:
        return None
    # "gpt-x, input_tokens" and "gpt-x, output_tokens" are one service to a reader.
    model = str(item.get("line_item") or "other").split(",")[0].strip()
    tokens = item.get("quantity") if item.get("quantity_unit") == "tokens" else None
    return cost_row(
        day,
        f"OpenAI {model}",
        value,
        currency=str(amount.get("currency") or "usd"),
        quantity=float(tokens) if tokens is not None else None,
        unit="tokens" if tokens is not None else None,
    )
