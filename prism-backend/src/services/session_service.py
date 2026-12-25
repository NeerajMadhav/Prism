"""Start a signed-in session: which organization it opens in, and its tokens.

Shared by password sign-in (`routers/auth.py`) and single sign-on (`routers/sso.py`).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import asyncpg

from src.config.settings import get_settings
from src.utils.security import create_access_token, generate_token, hash_token


async def issue_tokens(
    db: asyncpg.Connection, user_id: UUID, org_id: UUID, role: str, email: str
) -> dict[str, str]:
    access = create_access_token(user_id, org_id, role, email)
    raw_refresh = generate_token(64)
    expires_at = datetime.now(tz=UTC) + timedelta(days=get_settings().jwt_refresh_expiry_days)
    await db.execute(
        """
        INSERT INTO refresh_tokens (user_id, token_hash, expires_at)
        VALUES ($1, $2, $3)
        """,
        user_id,
        hash_token(raw_refresh),
        expires_at,
    )
    return {"access_token": access, "refresh_token": raw_refresh}


async def home_membership(db: asyncpg.Connection, user_id: UUID) -> asyncpg.Record | None:
    """The org a session opens in: the last one the user joined or switched to, else the oldest."""
    return await db.fetchrow(
        """
        SELECT u.email, tm.org_id, tm.role
        FROM team_members tm JOIN users u ON u.id = tm.user_id
        WHERE tm.user_id = $1 AND tm.invite_accepted = TRUE
        ORDER BY (tm.org_id IS NOT DISTINCT FROM u.default_org_id) DESC, tm.created_at ASC
        LIMIT 1
        """,
        user_id,
    )
