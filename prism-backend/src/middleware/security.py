"""HTTP hardening applied to every response, and a cap on request bodies.

What: security headers, `no-store` on API data, 413/411 for oversized or unsized bodies.
Why here: one ASGI layer covers error responses and new routes without per-route code.
How to find it: added in `src/main.py:create_app`.
"""

from __future__ import annotations

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.config.settings import get_settings

# The largest legitimate body is a cloud credential file of a few KB.
MAX_BODY_BYTES = 1_048_576
_DOCS_PATHS = ("/docs", "/redoc")


class SecurityMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.hsts = get_settings().is_production

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                if not path.startswith(_DOCS_PATHS):
                    headers["Content-Security-Policy"] = (
                        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                        "frame-ancestors 'none'"
                    )
                if path.startswith("/v1"):
                    # Billing data and tokens must not stay in shared or browser caches.
                    headers.setdefault("Cache-Control", "no-store")
                if self.hsts:
                    headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            await send(message)

        refusal = _refuse_body(Headers(scope=scope))
        if refusal is not None:
            await refusal(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)


def _refuse_body(headers: Headers) -> JSONResponse | None:
    length = headers.get("content-length")
    if length is None:
        # Without a length the size is unknown until it is all in memory.
        if "transfer-encoding" in headers:
            return JSONResponse({"error": "Content-Length is required"}, status_code=411)
        return None
    if not length.isdigit() or int(length) > MAX_BODY_BYTES:
        return JSONResponse({"error": "Request is too large"}, status_code=413)
    return None
