"""Recompute everything derived from an org's cost data.

Why one place: syncs, the daily job and cap edits all need the same order (tags, then
forecasts, then alerts that read forecasts), and one failing step must not stop the rest.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

from src.config.database import get_pool
from src.services.alert_service import AlertService
from src.services.forecast_service import ForecastService
from src.services.recommendation_service import RecommendationService
from src.services.virtual_tag_service import VirtualTagService
from src.utils.date_utils import utc_now
from src.utils.logger import get_logger

logger = get_logger(__name__)


async def refresh_org(org_id: UUID, *, provider_advice: bool = False) -> None:
    """Refresh tags, forecasts, recommendations and alerts for one org."""
    # Syncs rewrite at most last month and this one; older rows are already tagged.
    since = utc_now() - timedelta(days=62)
    steps: list[tuple[str, Callable[[Any], Awaitable[Any]]]] = [
        ("virtual_tags", lambda db: VirtualTagService.apply_after_sync(db, org_id, since)),
        ("forecasts", lambda db: ForecastService.compute_for_org(db, org_id)),
        (
            "recommendations",
            lambda db: RecommendationService.generate_for_org(
                db, org_id, provider_advice=provider_advice
            ),
        ),
    ]
    for name, step in steps:
        try:
            async with get_pool().acquire() as db:
                await step(db)
        except Exception:
            logger.exception("refresh_step_failed", step=name, org_id=str(org_id))
    await check_alerts(org_id)


async def check_alerts(org_id: UUID) -> None:
    """Evaluate alert rules; log instead of raising so callers' main work stands."""
    try:
        await AlertService().check_org(org_id)
    except Exception:
        logger.exception("alert_check_failed", org_id=str(org_id))
