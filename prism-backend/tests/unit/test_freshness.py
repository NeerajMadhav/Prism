"""Which days count as complete, per provider. Dates are fixed, so nothing depends on today."""

from datetime import date
from uuid import uuid4

import pytest

from src.services.connectors.registry import REGISTRY
from src.services.freshness import DELAYS, AccountFreshness, Freshness, complete_through

D = date


def test_every_provider_has_a_delay() -> None:
    assert set(DELAYS) == set(REGISTRY)
    assert all(d.usual <= d.longest for d in DELAYS.values())


@pytest.mark.parametrize(
    ("provider", "newest", "expected"),
    [
        ("aws", D(2026, 5, 20), D(2026, 5, 18)),  # today has begun to arrive
        ("aws", D(2026, 5, 18), D(2026, 5, 17)),  # late: the newest day may be partial
        ("azure", D(2026, 5, 17), D(2026, 5, 16)),  # pay-as-you-go, 72 hours behind
        ("snowflake", D(2026, 5, 19), D(2026, 5, 16)),
        ("oracle", D(2026, 5, 19), D(2026, 5, 17)),
        ("openai", D(2026, 5, 20), D(2026, 5, 19)),  # only today is open
        ("openai", D(2026, 5, 15), D(2026, 5, 19)),  # no usage since is really no usage
        ("aws", D(2026, 5, 1), D(2026, 5, 17)),  # nothing is running any more
        ("aws", None, None),
    ],
)
def test_complete_through(provider: str, newest: date | None, expected: date | None) -> None:
    assert complete_through(provider, D(2026, 5, 20), newest) == expected


def _of(*rows: tuple[str, date, bool]) -> Freshness:
    return Freshness([AccountFreshness(uuid4(), p, active, day) for p, day, active in rows])


def test_periods_compare_each_account_over_its_own_days() -> None:
    fresh = _of(("aws", D(2026, 5, 18), True), ("snowflake", D(2026, 5, 16), True))
    _, now, before = fresh.periods(D(2026, 5, 1), D(2026, 6, 1))
    assert now == [D(2026, 5, 19), D(2026, 5, 17)]
    assert before == [D(2026, 4, 19), D(2026, 4, 17)]


def test_periods_of_finished_short_and_not_started_months() -> None:
    done = _of(("aws", D(2026, 6, 5), True))
    assert done.periods(D(2026, 5, 1), D(2026, 6, 1))[1:] == ([D(2026, 6, 1)], [D(2026, 5, 1)])
    # 30 days of March against the whole of February, never beyond it.
    march = _of(("aws", D(2026, 3, 30), True))
    assert march.periods(D(2026, 3, 1), D(2026, 4, 1))[2] == [D(2026, 3, 1)]
    # On the 1st nothing of the new month is complete, so there is nothing to compare.
    first = _of(("aws", D(2026, 5, 30), True))
    assert first.periods(D(2026, 6, 1), D(2026, 7, 1))[1:] == ([D(2026, 6, 1)], [D(2026, 5, 1)])


def test_slowest_connected_account_decides_for_the_provider() -> None:
    fresh = _of(
        ("aws", D(2026, 5, 18), True), ("aws", D(2026, 5, 10), True), ("aws", D(2026, 1, 1), False)
    )
    assert fresh.by_provider() == {"aws": D(2026, 5, 10)}
    assert fresh.unfinished(D(2026, 5, 11)) == {}
    assert fresh.unfinished(D(2026, 5, 12)) == {"aws": D(2026, 5, 10)}
