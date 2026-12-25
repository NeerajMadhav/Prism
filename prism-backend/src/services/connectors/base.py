"""What every provider connector offers, with safe defaults.

A new connector only has to implement `get_cost_and_usage`; see
`src/services/connectors/registry.py` for how to register it.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from src.types.models import ConnectorResult, HealthCheckResult, PermissionCheck
from src.utils.date_utils import to_utc_day
from src.utils.logger import get_logger
from src.utils.retry import explain_http_error

logger = get_logger(__name__)


@dataclass(frozen=True)
class Probe:
    """A harmless call that only works when one permission is there."""

    permission: str
    purpose: str
    call: Callable[[], Awaitable[object]]


async def run_probes(account_id: str, probes: list[Probe]) -> HealthCheckResult:
    """Try every permission, so all the missing ones are reported at once."""
    outcomes = await asyncio.gather(*(probe.call() for probe in probes), return_exceptions=True)
    checks = []
    for probe, outcome in zip(probes, outcomes, strict=True):
        error = explain_http_error(outcome) if isinstance(outcome, BaseException) else None
        checks.append(PermissionCheck(probe.permission, probe.purpose, error is None, error))
    failed = [check for check in checks if not check.ok]
    if not failed:
        return HealthCheckResult(ok=True, checks=checks)
    logger.warning(
        "health_check_failed", account_id=account_id, failed=[check.name for check in failed]
    )
    if len(failed) == len(checks) and len({check.error for check in failed}) == 1:
        # The same answer to everything is a sign-in problem, not a missing permission.
        return HealthCheckResult(ok=False, error=failed[0].error)
    summary = " ".join(f"{check.name}: {check.error}" for check in failed)
    return HealthCheckResult(ok=False, error=summary, checks=checks)


class Connector(ABC):
    account_id: str

    @abstractmethod
    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        """Daily spend for [start_date, end_date), in the provider's own currency."""

    async def health_check(self) -> HealthCheckResult:
        """Make the same call a sync makes, so a pass means syncing will work."""
        today = datetime.now(tz=UTC).date()
        try:
            await self.get_cost_and_usage(today - timedelta(days=7), today)
            return HealthCheckResult(ok=True)
        except Exception as exc:
            message = explain_http_error(exc)
            logger.warning(
                "health_check_failed",
                connector=type(self).__name__,
                account_id=self.account_id,
                error=message,
            )
            return HealthCheckResult(ok=False, error=message)

    async def get_resources(self) -> list[dict[str, Any]]:
        return []

    async def get_commitments(self) -> list[dict[str, Any]]:
        return []

    async def get_recommendations(self) -> list[dict[str, Any]]:
        return []


def windows(start: date, end: date, days: int) -> Iterator[tuple[date, date]]:
    """Split [start, end) into pieces of at most `days`, for APIs that cap the range."""
    while start < end:
        stop = min(start + timedelta(days=days), end)
        yield start, stop
        start = stop


def cost_row(
    day: date,
    service: str,
    amount: float,
    *,
    region: str = "",
    currency: str = "USD",
    quantity: float | None = None,
    unit: str | None = None,
) -> ConnectorResult:
    """A row for providers that bill one amount (no separate amortized view)."""
    return ConnectorResult(
        time=to_utc_day(day),
        service=service,
        region=region,
        cost_usd=amount,
        cost_unblended_usd=amount,
        cost_amortized_usd=amount,
        usage_quantity=quantity,
        usage_unit=unit,
        currency=currency.upper(),
    )
