"""Application error types."""

from typing import Any


class AppError(Exception):
    """Intentional API error with HTTP status and optional machine code."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        # Extra fields for the response body, next to "error" and "code".
        self.data = data or {}
