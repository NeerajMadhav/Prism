"""Celery workers and the async bridge used by their sync task functions."""

import asyncio
from collections.abc import Awaitable, Callable

import asyncpg

from src.config.database import close_db, get_pool, init_db
from src.config.redis_client import close_redis, init_redis
from src.ws.ws_manager import mark_worker_process


def run_async[T](fn: Callable[[], Awaitable[T]]) -> T:
    """Run async code from a Celery task with its own DB pool and Redis client.

    asyncio.run creates a new event loop per task and asyncpg/redis connections are
    bound to the loop that opened them, so they must not outlive the task.
    """
    mark_worker_process()

    async def _runner() -> T:
        await init_db(min_size=1, max_size=4)
        await init_redis()
        try:
            return await fn()
        finally:
            await close_redis()
            await close_db()

    return asyncio.run(_runner())


def run_async_db[T](fn: Callable[[asyncpg.Connection], Awaitable[T]]) -> T:
    """Run an async callback that needs a single DB connection."""

    async def _with_conn() -> T:
        async with get_pool().acquire() as conn:
            return await fn(conn)

    return run_async(_with_conn)
