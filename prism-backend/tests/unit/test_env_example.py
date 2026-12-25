"""The example settings file must work when copied as it is, and never in production."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from src.config.settings import Settings

EXAMPLE = Path(__file__).parents[2] / ".env.example"


@pytest.fixture
def example_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            name, value = line.split("=", 1)
            monkeypatch.setenv(name, value)


def test_example_settings_load(example_env: None) -> None:
    settings = Settings(_env_file=None)
    assert settings.db_auto_migrate is None
    assert settings.auto_migrate is True


def test_example_settings_are_refused_in_production(
    example_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValidationError, match="Replace the example value"):
        Settings(_env_file=None)
