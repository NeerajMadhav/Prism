"""Databricks spend from the billing system tables, over the SQL Statement API.

What: daily DBU usage of the whole Databricks account, multiplied by list price.
Limits: system tables hold list prices, so a negotiated discount is entered by the user. The
cloud provider's own charges for the machines are in that provider's bill, not here.
Reference: https://docs.databricks.com/aws/en/admin/system-tables/billing
"""

from __future__ import annotations

import asyncio
import time
from datetime import date
from typing import Any

import httpx

from src.services.connectors.base import Connector, cost_row
from src.types.models import ConnectorResult
from src.utils.retry import with_retry

_STATEMENT_TIMEOUT_S = 300
_POLL_INTERVAL_S = 2.0

# Corrections arrive as extra rows with negative quantities, so a plain SUM is right.
_COST_SQL = """
SELECT CAST(u.usage_date AS STRING), u.billing_origin_product, u.cloud, p.currency_code,
       u.usage_unit, SUM(u.usage_quantity),
       SUM(u.usage_quantity * CAST(COALESCE(p.pricing.effective_list.default, p.pricing.default) AS DOUBLE))
FROM system.billing.usage u
JOIN system.billing.list_prices p
  ON p.sku_name = u.sku_name AND p.cloud = u.cloud AND p.usage_unit = u.usage_unit
 AND u.usage_end_time >= p.price_start_time
 AND (p.price_end_time IS NULL OR u.usage_end_time < p.price_end_time)
WHERE u.account_id = :account_id AND u.usage_date >= :start_date AND u.usage_date < :end_date
GROUP BY 1, 2, 3, 4, 5
"""


class DatabricksError(RuntimeError):
    """A statement failed; the message is Databricks' own."""


class DatabricksConnector(Connector):
    def __init__(self, credentials: dict[str, Any], account_id: str) -> None:
        self.account_id = account_id
        self._base = f"https://{credentials['workspace_host']}"
        self._login = (credentials["client_id"], credentials["client_secret"])
        self._warehouse = credentials["warehouse_id"]
        self._price_factor = 1 - float(credentials.get("discount_percent") or 0) / 100

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        binds = {
            "account_id": (self.account_id, "STRING"),
            "start_date": (start_date.isoformat(), "DATE"),
            "end_date": (end_date.isoformat(), "DATE"),
        }
        rows = await with_retry(lambda: self._query(_COST_SQL, binds))
        return [
            cost_row(
                date.fromisoformat(day),
                f"Databricks {str(product or 'other').replace('_', ' ').title()}",
                float(amount) * self._price_factor,
                region=str(cloud or ""),
                currency=str(currency or "USD"),
                quantity=float(quantity or 0),
                unit=unit,
            )
            for day, product, cloud, currency, unit, quantity, amount in rows
            if float(amount or 0) != 0
        ]

    async def _query(self, sql: str, binds: dict[str, tuple[str, str]]) -> list[list[Any]]:
        async with httpx.AsyncClient(
            base_url=self._base, timeout=90.0, follow_redirects=False
        ) as client:
            token = await client.post(
                "/oidc/v1/token",
                auth=self._login,
                data={"grant_type": "client_credentials", "scope": "sql"},
            )
            token.raise_for_status()
            client.headers["Authorization"] = f"Bearer {token.json()['access_token']}"
            resp = await client.post(
                "/api/2.0/sql/statements",
                json={
                    "warehouse_id": self._warehouse,
                    "statement": sql,
                    "wait_timeout": "30s",
                    "on_wait_timeout": "CONTINUE",
                    "disposition": "INLINE",
                    "format": "JSON_ARRAY",
                    "parameters": [
                        {"name": name, "value": value, "type": kind}
                        for name, (value, kind) in binds.items()
                    ],
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            deadline = time.monotonic() + _STATEMENT_TIMEOUT_S
            # A stopped warehouse takes minutes to start, so the first answer is often PENDING.
            while payload["status"]["state"] in ("PENDING", "RUNNING"):
                if time.monotonic() > deadline:
                    raise DatabricksError("The Databricks query took too long")
                await asyncio.sleep(_POLL_INTERVAL_S)
                resp = await client.get(f"/api/2.0/sql/statements/{payload['statement_id']}")
                resp.raise_for_status()
                payload = resp.json()
            if payload["status"]["state"] != "SUCCEEDED":
                error = payload["status"].get("error") or {}
                raise DatabricksError(error.get("message") or "Databricks could not run the query")
            chunk = payload.get("result") or {}
            rows: list[list[Any]] = list(chunk.get("data_array") or [])
            while (index := chunk.get("next_chunk_index")) is not None:
                resp = await client.get(
                    f"/api/2.0/sql/statements/{payload['statement_id']}/result/chunks/{index}"
                )
                resp.raise_for_status()
                chunk = resp.json()
                rows.extend(chunk.get("data_array") or [])
        return rows
