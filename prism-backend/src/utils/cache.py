"""Dashboard cache invalidation helpers."""

from src.config.redis_client import redis_available, redis_scan_delete
from src.utils.logger import get_logger

logger = get_logger(__name__)


async def invalidate_dashboard_cache(org_id: str) -> None:
    """Delete every cached dashboard view for an org (no-op without Redis).

    Keys carry month, view, page and provider suffixes, and one sync can restate a past
    month, so listing exact keys here always missed some and served stale totals.
    """
    if not redis_available():
        return
    count = await redis_scan_delete(f"dash:{org_id}:*")
    logger.info("dashboard_cache_invalidated", org_id=org_id, count=count)
