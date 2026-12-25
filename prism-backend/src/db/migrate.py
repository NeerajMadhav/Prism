"""Apply src/db/schema.sql to the configured database.

What: runs the idempotent schema so new and existing databases match the code.
Why: features fail at runtime when a column or table is missing; psql is not needed.
How: `python -m src.db.migrate`, or automatically at API startup outside production.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import asyncpg

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
# Arbitrary constant: serialises concurrent API instances applying the schema at boot.
_LOCK_KEY = 7_746_001


async def apply_schema(conn: asyncpg.Connection) -> None:
    """Run the whole schema in one transaction."""
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", _LOCK_KEY)
        await conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"), timeout=600)


async def _main() -> None:
    from src.config.settings import get_settings

    conn = await asyncpg.connect(get_settings().database_url)
    try:
        await apply_schema(conn)
    finally:
        await conn.close()
    print("Schema is up to date.")


if __name__ == "__main__":
    asyncio.run(_main())
