"""Error logs must never leak secrets held in local variables, nor crash on a narrow console."""

from __future__ import annotations

import io
import sys

import pytest
import structlog

from src.utils.logger import configure_logging


def test_error_log_hides_locals_and_survives_a_narrow_console(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    configure_logging()

    def connect() -> None:
        password = "-".join(["very", "secret", "value"])
        raise RuntimeError(f"refused \u2502 {len(password)}")

    try:
        connect()
    except RuntimeError:
        structlog.get_logger("test").exception("sync_failed")

    sys.stdout.flush()
    written = raw.getvalue().decode("cp1252")
    assert "RuntimeError: refused" in written
    assert "very-secret-value" not in written
