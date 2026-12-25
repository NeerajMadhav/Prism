"""Azure Cost Management connector via httpx + azure-identity.

Aligned with Microsoft docs:
- Daily granularity max range = 31 days (chunk longer windows)
- timePeriod from/to are inclusive (use 00:00:00Z .. 23:59:59Z)
- Follow properties.nextLink for pagination (max ~5000 rows/page)
- UsageDate is YYYYMMDD number
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from azure.identity import ClientSecretCredential

from src.services.connectors.base import Probe, run_probes
from src.services.connectors.tags import normalize_tags
from src.types.models import ConnectorResult, HealthCheckResult
from src.utils.date_utils import to_utc_day
from src.utils.logger import get_logger
from src.utils.retry import with_retry

logger = get_logger(__name__)

COST_API_VERSION = "2023-11-01"
ADVISOR_API_VERSION = "2023-01-01"
_ARM = "https://management.azure.com"
# https://learn.microsoft.com — Daily granularity max 31 days
_AZURE_DAILY_MAX_DAYS = 31


def _parse_azure_usage_date(raw: Any) -> date | None:
    """Parse Azure UsageDate (YYYY-MM-DD or YYYYMMDD int/string) to a calendar date."""
    if raw is None:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, (int, float)):
        s = f"{int(raw):08d}"
    else:
        s = str(raw).strip()
    if not s:
        return None
    if s.isdigit() and len(s) == 8:
        return date(int(s[0:4]), int(s[4:6]), int(s[6:8]))
    return date.fromisoformat(s[:10])


def _azure_daily_windows(start: date, end_exclusive: date) -> list[tuple[date, date]]:
    """Split [start, end_exclusive) into inclusive windows of at most 31 days."""
    if end_exclusive <= start:
        return []
    windows: list[tuple[date, date]] = []
    cur = start
    last = end_exclusive - timedelta(days=1)
    while cur <= last:
        chunk_end = min(cur + timedelta(days=_AZURE_DAILY_MAX_DAYS - 1), last)
        windows.append((cur, chunk_end))
        cur = chunk_end + timedelta(days=1)
    return windows


def _parse_advisor(item: dict[str, Any]) -> dict[str, Any]:
    """Turn one Advisor entry into a PRISM recommendation (amounts in savingsCurrency)."""
    props = item.get("properties", {})
    extra = props.get("extendedProperties") or {}
    short = props.get("shortDescription") or {}
    annual = extra.get("annualSavingsAmount")
    savings = float(annual) / 12 if annual else float(extra.get("savingsAmount") or 0)
    problem = short.get("problem") or "Azure Advisor cost recommendation"
    target = props.get("impactedValue")
    reserved = "reserv" in problem.lower() or "savings plan" in problem.lower()
    return {
        "key": f"advisor:{item.get('name') or item.get('id')}",
        "type": "commitment" if reserved else "rightsizing",
        "title": f"{problem} ({target})" if target else problem,
        "description": short.get("solution") or problem,
        "savings": savings,
        "currency": str(extra.get("savingsCurrency") or "USD").upper(),
        "confidence": {"High": "high", "Medium": "medium"}.get(props.get("impact", ""), "low"),
    }


class AzureConnector:
    """Query Azure Cost Management for daily spend."""

    def __init__(self, credentials: dict[str, Any], account_id: str, default_currency: str = "USD") -> None:
        self.tenant_id = credentials["tenant_id"]
        self.client_id = credentials["client_id"]
        self.client_secret = credentials["client_secret"]
        self.subscription_id = credentials["subscription_id"]
        self.account_id = account_id
        # Only used when a response omits the Currency column.
        self.default_currency = default_currency
        self._credential = ClientSecretCredential(
            tenant_id=self.tenant_id,
            client_id=self.client_id,
            client_secret=self.client_secret,
        )

    async def _token(self) -> str:
        # azure-identity's sync client blocks on the network; keep it off the event loop.
        token = await asyncio.to_thread(self._credential.get_token, f"{_ARM}/.default")
        return token.token

    async def health_check(self) -> HealthCheckResult:
        yesterday = datetime.now(tz=UTC).date() - timedelta(days=1)
        return await run_probes(
            self.account_id,
            [
                Probe(
                    "Microsoft.CostManagement/*/read",
                    "Daily costs",
                    lambda: with_retry(lambda: self._query_window(yesterday, yesterday)),
                ),
                Probe(
                    "Microsoft.Advisor/recommendations/read",
                    "Savings advice",
                    self._advisor_allowed,
                ),
            ],
        )

    async def _advisor_allowed(self) -> None:
        try:
            await self.get_recommendations()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                raise
            # Advisor switched off or busy is not a missing permission; costs still sync.
            logger.info("azure_advisor_unavailable", status=exc.response.status_code)

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        """Fetch daily ActualCost for [start_date, end_date) exclusive end (AWS-compatible)."""
        results: list[ConnectorResult] = []
        for win_start, win_end in _azure_daily_windows(start_date, end_date):
            chunk = await with_retry(lambda s=win_start, e=win_end: self._query_window(s, e), max_retries=5)
            results.extend(chunk)
        return results

    async def _query_window(self, from_day: date, to_day: date) -> list[ConnectorResult]:
        body = {
            "type": "ActualCost",
            "timeframe": "Custom",
            "timePeriod": {
                "from": f"{from_day.isoformat()}T00:00:00Z",
                "to": f"{to_day.isoformat()}T23:59:59Z",
            },
            "dataset": {
                "granularity": "Daily",
                "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
                "grouping": [
                    {"type": "Dimension", "name": "ServiceName"},
                    {"type": "Dimension", "name": "ResourceLocation"},
                ],
            },
        }
        url: str | None = (
            f"https://management.azure.com/subscriptions/{self.subscription_id}"
            f"/providers/Microsoft.CostManagement/query?api-version={COST_API_VERSION}"
        )
        headers = {
            "Authorization": f"Bearer {await self._token()}",
            "Content-Type": "application/json",
        }
        out: list[ConnectorResult] = []
        seen_cursors: set[str] = set()
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=False) as client:
            while url:
                # nextLink pages are POSTs with the same body; a GET is rejected.
                resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                payload = resp.json()
                out.extend(self._parse_cost_rows(payload))
                next_link = payload.get("properties", {}).get("nextLink") or None
                if next_link and next_link in seen_cursors:
                    logger.warning(
                        "azure_nextlink_cycle",
                        account_id=self.account_id,
                        cursor=next_link[:120],
                    )
                    break
                if next_link and not next_link.startswith(f"{_ARM}/"):
                    raise RuntimeError("Azure returned an unexpected nextLink host")
                if next_link:
                    seen_cursors.add(next_link)
                url = next_link
        return out

    def _parse_cost_rows(self, payload: dict[str, Any]) -> list[ConnectorResult]:
        props = payload.get("properties", {})
        columns = [c.get("name") for c in props.get("columns", [])]
        rows = props.get("rows", [])
        results: list[ConnectorResult] = []
        for row in rows:
            data = dict(zip(columns, row, strict=False))
            # Prefer Cost; fall back to PreTaxCost (common in some scopes)
            cost_local = float(data.get("Cost") or data.get("PreTaxCost") or 0)
            # Negative rows are refunds and credits; dropping them overstates spend.
            if cost_local == 0:
                continue
            day = _parse_azure_usage_date(data.get("UsageDate") or data.get("Date"))
            if day is None:
                continue
            service = str(data.get("ServiceName") or "Unknown")
            region = str(
                data.get("ResourceLocation")
                or data.get("ResourceGroupName")
                or data.get("ResourceGroup")
                or ""
            )
            tags = normalize_tags(data.get("Tags") if isinstance(data.get("Tags"), dict) else {})
            results.append(
                ConnectorResult(
                    time=to_utc_day(day),
                    service=service,
                    region=region,
                    cost_usd=cost_local,
                    cost_unblended_usd=cost_local,
                    cost_amortized_usd=cost_local,
                    tags=tags,
                    currency=str(data.get("Currency") or self.default_currency).upper(),
                )
            )
        return results

    async def get_resources(self) -> list[dict[str, Any]]:
        # ponytail: full ARM inventory is heavy; cost-derived names suffice for v1
        return []

    async def get_recommendations(self) -> list[dict[str, Any]]:
        """Azure Advisor's cost recommendations for the subscription."""
        url: str | None = (
            f"{_ARM}/subscriptions/{self.subscription_id}/providers/Microsoft.Advisor"
            f"/recommendations?api-version={ADVISOR_API_VERSION}&$filter=Category eq 'Cost'"
        )
        headers = {"Authorization": f"Bearer {await self._token()}"}
        out: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=False) as client:
            while url:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                payload = resp.json()
                out.extend(_parse_advisor(item) for item in payload.get("value", []))
                url = payload.get("nextLink") or None
                if url and not url.startswith(f"{_ARM}/"):
                    raise RuntimeError("Azure returned an unexpected nextLink host")
        return out

    async def get_commitments(self) -> list[dict[str, Any]]:
        return []
