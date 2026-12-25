"""Snowflake cost connector over the SQL REST API with key-pair authentication.

What: daily spend by service, plus idle-warehouse recommendations.
Why REST: httpx and python-jose are already dependencies; the Snowflake driver is large
and blocking.
How to find it: chosen by `get_connector("snowflake", ...)`. Setup SQL is in
`src/services/connectors/permissions.py`.

Two cost sources; the credentials decide, so totals never mix sources between syncs:
- no `credit_price_usd`: ORGANIZATION_USAGE.USAGE_IN_CURRENCY_DAILY, i.e. billed amounts.
- `credit_price_usd` set: ACCOUNT_USAGE credits x that price, for accounts that cannot
  read organization billing (for example those bought through a reseller).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from cryptography.hazmat.primitives import serialization
from jose import jwt

from src.services.connectors.base import Probe, run_probes
from src.services.connectors.keys import load_private_key
from src.types.models import ConnectorResult, HealthCheckResult
from src.utils.date_utils import to_utc_day
from src.utils.retry import with_retry

_STATEMENT_TIMEOUT_S = 300
_POLL_INTERVAL_S = 2.0

_BILLED_SQL = """
SELECT TO_CHAR(USAGE_DATE, 'YYYY-MM-DD'), COALESCE(SERVICE_TYPE, USAGE_TYPE), REGION,
       CURRENCY, SUM(USAGE_IN_CURRENCY)
FROM SNOWFLAKE.ORGANIZATION_USAGE.USAGE_IN_CURRENCY_DAILY
WHERE ACCOUNT_LOCATOR = CURRENT_ACCOUNT() AND ACCOUNT_NAME = CURRENT_ACCOUNT_NAME()
  AND USAGE_DATE >= TO_DATE(?) AND USAGE_DATE < TO_DATE(?)
GROUP BY 1, 2, 3, 4
"""

_CREDITS_SQL = """
SELECT TO_CHAR(USAGE_DATE, 'YYYY-MM-DD'), SERVICE_TYPE, CURRENT_REGION(), SUM(CREDITS_BILLED)
FROM SNOWFLAKE.ACCOUNT_USAGE.METERING_DAILY_HISTORY
WHERE USAGE_DATE >= TO_DATE(?) AND USAGE_DATE < TO_DATE(?)
GROUP BY 1, 2, 3
"""

# CREDITS_ATTRIBUTED_COMPUTE_QUERIES excludes idle time, so the gap to
# CREDITS_USED_COMPUTE is what the warehouse burned while running nothing.
# It is NULL for adaptive warehouses, which have no idle time to recover.
_IDLE_SQL = """
SELECT WAREHOUSE_NAME, SUM(CREDITS_USED_COMPUTE),
       SUM(CREDITS_USED_COMPUTE - CREDITS_ATTRIBUTED_COMPUTE_QUERIES)
FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY
WHERE START_TIME >= DATEADD('day', -30, CURRENT_TIMESTAMP()) AND WAREHOUSE_ID > 0
  AND CREDITS_ATTRIBUTED_COMPUTE_QUERIES IS NOT NULL
GROUP BY 1
"""

# Both views PRISM reads through the USAGE_VIEWER role.
_USAGE_PROBE_SQL = """
SELECT 1 FROM SNOWFLAKE.ACCOUNT_USAGE.METERING_DAILY_HISTORY
UNION ALL SELECT 1 FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY LIMIT 1
"""

_PRICE_SQL = """
SELECT CURRENCY, SUM(USAGE_IN_CURRENCY) / NULLIF(SUM(USAGE), 0)
FROM SNOWFLAKE.ORGANIZATION_USAGE.USAGE_IN_CURRENCY_DAILY
WHERE ACCOUNT_LOCATOR = CURRENT_ACCOUNT() AND ACCOUNT_NAME = CURRENT_ACCOUNT_NAME()
  AND SERVICE_TYPE = 'WAREHOUSE_METERING' AND USAGE_DATE >= DATEADD('day', -30, CURRENT_DATE())
GROUP BY 1
"""


class SnowflakeError(RuntimeError):
    """A SQL statement failed; the message is Snowflake's own."""


def normalize_account_identifier(value: str) -> str:
    """Canonical `ORG-ACCOUNT` (or `LOCATOR.region`) form, also stored as the account ID."""
    return value.strip().upper().removesuffix(".SNOWFLAKECOMPUTING.COM")


class SnowflakeConnector:
    """Read spend from the SNOWFLAKE shared database."""

    def __init__(self, credentials: dict[str, Any], account_id: str) -> None:
        self.account = normalize_account_identifier(credentials["account_identifier"])
        self.user = str(credentials["username"]).strip().upper()
        self.warehouse = credentials["warehouse"]
        self.role = credentials["role"]
        price = credentials.get("credit_price_usd")
        self.credit_price_usd = float(price) if price else None
        self.account_id = account_id
        self._key = load_private_key(
            credentials["private_key"], credentials.get("private_key_passphrase")
        )
        # Hostnames cannot contain underscores; Snowflake serves them as hyphens.
        self._base = f"https://{self.account.lower().replace('_', '-')}.snowflakecomputing.com"

    def _jwt(self) -> str:
        public_der = self._key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        fingerprint = base64.b64encode(hashlib.sha256(public_der).digest()).decode()
        # A locator's region suffix belongs in the hostname but not in the token.
        subject = f"{self.account.split('.')[0]}.{self.user}"
        now = int(time.time())
        pem = self._key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        claims = {
            "iss": f"{subject}.SHA256:{fingerprint}",
            "sub": subject,
            "iat": now,
            "exp": now + 3000,
        }
        return str(jwt.encode(claims, pem, algorithm="RS256"))

    async def _query(self, sql: str, binds: tuple[str, ...] = ()) -> list[list[Any]]:
        """Run one statement and return every row (values arrive as strings)."""
        headers = {
            "Authorization": f"Bearer {self._jwt()}",
            "X-Snowflake-Authorization-Token-Type": "KEYPAIR_JWT",
            "Accept": "application/json",
            "User-Agent": "PRISM/1.0",
        }
        body: dict[str, Any] = {
            "statement": sql,
            "timeout": _STATEMENT_TIMEOUT_S,
            "warehouse": self.warehouse,
            "role": self.role,
        }
        if binds:
            body["bindings"] = {
                str(i): {"type": "TEXT", "value": v} for i, v in enumerate(binds, start=1)
            }
        url = f"{self._base}/api/v2/statements"
        async with httpx.AsyncClient(timeout=90.0, follow_redirects=False) as client:
            resp = await client.post(url, headers=headers, json=body)
            deadline = time.monotonic() + _STATEMENT_TIMEOUT_S
            handle_url = ""
            while resp.status_code == 202 or (handle_url and resp.status_code == 429):
                if time.monotonic() > deadline:
                    raise SnowflakeError("Snowflake query timed out")
                handle_url = handle_url or f"{url}/{resp.json()['statementHandle']}"
                await asyncio.sleep(_POLL_INTERVAL_S)
                resp = await client.get(handle_url, headers=headers)
            if resp.status_code == 422:
                raise SnowflakeError(resp.json().get("message") or "Snowflake rejected the query")
            resp.raise_for_status()
            payload = resp.json()
            rows: list[list[Any]] = list(payload.get("data") or [])
            partitions = payload.get("resultSetMetaData", {}).get("partitionInfo") or []
            for index in range(1, len(partitions)):
                part = await client.get(
                    f"{url}/{payload['statementHandle']}",
                    params={"partition": index},
                    headers=headers,
                )
                part.raise_for_status()
                rows.extend(part.json().get("data") or [])
        return rows

    async def health_check(self) -> HealthCheckResult:
        probes = [Probe("USAGE_VIEWER", "Warehouse use", lambda: self._query(_USAGE_PROBE_SQL))]
        if self.credit_price_usd is None:
            probes.insert(
                0, Probe("ORGANIZATION_BILLING_VIEWER", "Billed amounts", self._try_billing)
            )
        return await run_probes(self.account_id, probes)

    async def _try_billing(self) -> None:
        today = datetime.now(tz=UTC).date()
        try:
            await self.get_cost_and_usage(today - timedelta(days=7), today)
        except SnowflakeError as exc:
            raise SnowflakeError(
                f"{exc} If this account cannot read organization billing, "
                "enter your price per credit instead."
            ) from exc

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        """Daily spend for [start_date, end_date)."""
        binds = (start_date.isoformat(), end_date.isoformat())
        price = self.credit_price_usd
        sql = _BILLED_SQL if price is None else _CREDITS_SQL
        rows = await with_retry(lambda: self._query(sql, binds))
        results: list[ConnectorResult] = []
        for row in rows:
            day = date.fromisoformat(row[0])
            if price is None:
                currency, amount, credits = str(row[3] or "USD").upper(), float(row[4] or 0), None
            else:
                credits = float(row[3] or 0)
                currency, amount = "USD", credits * price
            if amount == 0:
                continue
            results.append(
                ConnectorResult(
                    time=to_utc_day(day),
                    service=_service_label(row[1]),
                    region=str(row[2] or ""),
                    cost_usd=amount,
                    cost_unblended_usd=amount,
                    cost_amortized_usd=amount,
                    usage_quantity=credits,
                    usage_unit="credits" if credits is not None else None,
                    currency=currency,
                )
            )
        return results

    async def get_resources(self) -> list[dict[str, Any]]:
        return []

    async def get_commitments(self) -> list[dict[str, Any]]:
        return []

    async def get_recommendations(self) -> list[dict[str, Any]]:
        """Warehouses that spend a large share of their credits idle."""
        idle_rows = await self._query(_IDLE_SQL)
        currency, price = "USD", self.credit_price_usd
        if price is None:
            priced = await self._query(_PRICE_SQL)
            if priced and priced[0][1]:
                currency, price = str(priced[0][0] or "USD").upper(), float(priced[0][1])
        out: list[dict[str, Any]] = []
        for name, used_raw, idle_raw in idle_rows:
            used, idle = float(used_raw or 0), float(idle_raw or 0)
            # Below 10 credits or 25% idle, tuning auto-suspend is not worth the effort.
            if idle < 10 or used <= 0 or idle / used < 0.25:
                continue
            out.append(
                {
                    "key": f"idle_warehouse:{name}",
                    "type": "idle_resource",
                    "title": f"Reduce idle time on Snowflake warehouse {name}",
                    "description": (
                        f"{name} used {used:,.0f} credits in the last 30 days, and "
                        f"{idle:,.0f} of them ({idle / used:.0%}) ran no queries. Lower its "
                        "AUTO_SUSPEND to 60 seconds, or merge it with another warehouse."
                    ),
                    "savings": idle * (price or 0),
                    "currency": currency,
                    "confidence": "medium",
                }
            )
        return out


def _service_label(raw: Any) -> str:
    """`WAREHOUSE_METERING` -> `Snowflake Warehouse Metering`."""
    return f"Snowflake {str(raw or 'Other').replace('_', ' ').title()}"
