"""Request limits, and a lockout for repeated failed sign-ins.

What: 300 requests a minute per caller by default; `limit_by_ip` for sign-in style routes;
`limiter.limit` on routes that call a provider or send mail.
Why per caller: people in one office share an address, so limits follow the signed-in
user and use the address only when nobody is signed in.
Storage is Redis when configured, else memory; if Redis stops answering, memory takes over.
Behind a proxy, set FORWARDED_ALLOW_IPS so uvicorn reports the real client address.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from limits import parse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from src.config.settings import get_settings
from src.utils.logger import get_logger
from src.utils.security import decode_access_token

logger = get_logger(__name__)

_FAILED_SIGN_INS = parse("10/15minutes")


def caller_key(request: Request) -> str:
    """Signed-in user, else client address.

    API keys count by address: they are not verified yet here, and made-up keys must not each
    get a fresh allowance.
    """
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        try:
            return f"user:{decode_access_token(token)['sub']}"
        except ValueError:
            pass
    return _address(request)


def _address(request: Request) -> str:
    return f"ip:{get_remote_address(request)}"


_redis_url = get_settings().redis_url.strip()
limiter = Limiter(
    key_func=caller_key,
    default_limits=["300/minute"],
    storage_uri=_redis_url or "memory://",
    storage_options={"socket_connect_timeout": 1, "socket_timeout": 1} if _redis_url else {},
    in_memory_fallback_enabled=True,
)


def limit_by_ip(rule: str) -> Callable[..., Any]:
    """Limit for routes used before sign-in, always counted per client address."""
    return limiter.limit(rule, key_func=_address)


def rate_limited(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """429 with a wait time people and clients can act on (sync: slowapi requires it)."""
    wait = 60
    current = getattr(request.state, "view_rate_limit", None)
    if current is not None:
        try:
            reset_at = limiter.limiter.get_window_stats(current[0], *current[1])[0]
            wait = max(int(reset_at - time.time()) + 1, 1)
        except Exception as stats_exc:
            logger.warning("rate_limit_stats_failed", error=str(stats_exc))
    human = f"{wait} seconds" if wait < 90 else f"{round(wait / 60)} minutes"
    return JSONResponse(
        status_code=429,
        content={"error": f"Too many requests. Try again in {human}.", "code": "rate_limited"},
        headers={"Retry-After": str(wait)},
    )


class SignInGuard:
    """Pauses password checks for an email after repeated failures, from any address.

    Unknown emails count too, so the pause does not reveal which accounts exist. Password reset
    and single sign-on keep working, so a stranger cannot shut the owner out completely.
    """

    @staticmethod
    def _run(action: str, email: str) -> bool | None:
        if not limiter.enabled:
            return None
        try:
            return bool(getattr(limiter.limiter, action)(_FAILED_SIGN_INS, "sign-in", email))
        except Exception as exc:
            logger.warning("sign_in_guard_failed", error=str(exc))
            return None

    @classmethod
    def blocked(cls, email: str) -> bool:
        return cls._run("test", email) is False

    @classmethod
    def failed(cls, email: str) -> None:
        cls._run("hit", email)

    @classmethod
    def succeeded(cls, email: str) -> None:
        cls._run("clear", email)
