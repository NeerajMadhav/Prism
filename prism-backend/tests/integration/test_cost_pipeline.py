"""Sync accuracy, scheduling, recommendations, alerts and monthly reports, end to end."""

from __future__ import annotations

import base64
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient

from src.services import scheduler
from src.services.alert_service import AlertService
from src.services.connectors.permissions import org_external_id
from src.services.recommendation_service import RecommendationService
from src.services.refresh import refresh_org
from src.services.report_service import ReportService, next_send_at, previous_month
from src.types.models import ConnectorResult
from src.utils.date_utils import UTC, to_utc_day, utc_now
from src.workers.sync_worker import run_sync_inline, sync_window

TODAY = utc_now().date()


def _row(day: date, cost: float, service: str = "EC2", currency: str = "USD") -> ConnectorResult:
    return ConnectorResult(
        time=to_utc_day(day),
        service=service,
        region="us",
        cost_usd=cost,
        cost_unblended_usd=cost,
        cost_amortized_usd=cost,
        currency=currency,
    )


def _provider(rows: Any = None, error: Exception | None = None, advice: Any = None) -> Any:
    connector = MagicMock()
    connector.get_cost_and_usage = AsyncMock(return_value=rows or [], side_effect=error)
    connector.get_resources = AsyncMock(return_value=[])
    connector.get_recommendations = AsyncMock(return_value=advice or [])
    connector.get_commitments = AsyncMock(return_value=[])
    return connector


async def _sync(account: dict, connector: Any, rate: float = 1.0) -> dict:
    with (
        patch("src.workers.sync_worker.get_connector", return_value=connector),
        patch("src.services.recommendation_service.get_connector", return_value=connector),
        patch("src.workers.sync_worker.get_usd_rate", AsyncMock(return_value=rate)),
    ):
        return await run_sync_inline(account["account_id"], account["org_id"])


async def _seed_days(db: Any, account: dict, days: list[tuple[date, float]], service: str) -> None:
    await db.executemany(
        """
        INSERT INTO cost_records (org_id, account_id, provider, time, service, region,
          cost_usd, cost_unblended_usd, cost_amortized_usd)
        VALUES ($1, $2, 'aws', $3, $4, 'us', $5, $5, $5)
        """,
        [(account["org_id"], account["account_id"], to_utc_day(d), service, c) for d, c in days],
    )


@pytest.fixture
async def account(clean_db: Any, seeded_costs: dict) -> dict:
    """A connected account with no cost rows."""
    await clean_db.execute("DELETE FROM cost_records")
    return seeded_costs


async def test_sync_converts_merges_and_drops_vanished_rows(clean_db: Any, account: dict) -> None:
    rows = [_row(TODAY, 100, currency="INR"), _row(TODAY, 50, currency="INR"), _row(TODAY, 7, "S3")]
    await _sync(account, _provider(rows), rate=0.5)
    assert await clean_db.fetchval("SELECT SUM(cost_usd) FROM cost_records") == 78.5

    await _sync(account, _provider([_row(TODAY, 10)]))
    left = await clean_db.fetch("SELECT service, cost_usd FROM cost_records")
    assert [(r["service"], r["cost_usd"]) for r in left] == [("EC2", 10)]

    # An empty answer is treated as a hiccup, not as spend going to zero.
    await _sync(account, _provider([]))
    assert await clean_db.fetchval("SELECT COUNT(*) FROM cost_records") == 1


def test_sync_window_covers_month_close_and_outages() -> None:
    synced = {"last_sync": datetime(2026, 1, 1, tzinfo=UTC), "data_as_of": date(2026, 5, 20)}
    assert sync_window(synced, False, date(2026, 5, 20)) == date(2026, 5, 1)
    assert sync_window(synced, False, date(2026, 6, 3)) == date(2026, 5, 1)
    assert sync_window(synced, False, date(2026, 9, 20)) == date(2026, 5, 1)
    never = {"last_sync": None, "data_as_of": None}
    assert (date(2026, 5, 20) - sync_window(never, False, date(2026, 5, 20))).days == 395


async def test_sync_failure_alerts_on_second_failure_and_clears(
    clean_db: Any, account: dict
) -> None:
    count = "SELECT COUNT(*) FROM alerts WHERE type = 'sync_failure' AND acknowledged_at IS NULL"
    for expected in (0, 1, 1):
        with pytest.raises(RuntimeError):
            await _sync(account, _provider(error=RuntimeError("AccessDenied")))
        assert await clean_db.fetchval(count) == expected
    status = await clean_db.fetchrow("SELECT last_sync_status, last_sync_error FROM cloud_accounts")
    assert tuple(status) == ("failed", "AccessDenied")
    await _sync(account, _provider([_row(TODAY, 1)]))
    assert await clean_db.fetchval(count) == 0


async def test_service_change_compares_with_previous_month_only(
    client: AsyncClient, auth_headers: dict, clean_db: Any, account: dict
) -> None:
    month = TODAY.replace(day=1)
    await _seed_days(clean_db, account, [(month, 150), (previous_month(), 100)], "EC2")
    res = await client.get(f"/v1/orgs/{account['org_id']}/costs/by-service", headers=auth_headers)
    item = res.json()["data"][0]
    assert (item["prev_month_usd"], item["change_pct"]) == (100, 50)
    # Later days of last month have no counterpart in a month that has only run one day.
    later = previous_month() + timedelta(days=9)
    await _seed_days(clean_db, account, [(later, 900)], "EC2")
    summary = await client.get(f"/v1/orgs/{account['org_id']}/costs", headers=auth_headers)
    assert summary.json()["prev_month_total_usd"] == 100
    closed = await client.get(
        f"/v1/orgs/{account['org_id']}/costs?month={previous_month():%Y-%m}", headers=auth_headers
    )
    assert closed.json()["total_usd"] == 1000
    bad = await client.get(
        f"/v1/orgs/{account['org_id']}/costs?month=2026-13", headers=auth_headers
    )
    assert bad.status_code == 400


async def test_cap_alert_fires_once_at_highest_threshold(
    client: AsyncClient, auth_headers: dict, clean_db: Any, account: dict
) -> None:
    await _seed_days(clean_db, account, [(TODAY, 95)], "EC2")
    cap = await client.post(
        f"/v1/orgs/{account['org_id']}/caps/",
        headers=auth_headers,
        json={"name": "AWS", "scope": "platform", "scope_value": "aws", "cap_amount": 100},
    )
    assert cap.json()["pct_used"] == 95
    await AlertService().check_org(account["org_id"])
    rows = await clean_db.fetch("SELECT threshold_percent, severity FROM alerts")
    assert [(int(r[0]), r[1]) for r in rows] == [(90, "warning")]


async def test_spike_and_provider_advice_become_recommendations(
    clean_db: Any, account: dict
) -> None:
    days = [(TODAY - timedelta(days=i), 60.0 if i <= 8 else 10.0) for i in range(1, 37)]
    await _seed_days(clean_db, account, days, "EC2")
    advice = [
        {
            "key": "terminate:i-1",
            "type": "idle_resource",
            "title": "Stop idle EC2 instance",
            "description": "Idle",
            "savings": 40.0,
            "confidence": "high",
        }
    ]

    async def run(items: list, *, provider_advice: bool = True) -> int:
        with patch(
            "src.services.recommendation_service.get_connector",
            return_value=_provider(advice=items),
        ):
            async with clean_db.acquire() as db:
                return await RecommendationService.generate_for_org(
                    db, account["org_id"], provider_advice=provider_advice
                )

    assert await run(advice) == 2
    assert await run(advice) == 0  # running again updates, never duplicates
    types = "SELECT array_agg(type ORDER BY type) FROM recommendations WHERE status = 'open'"
    assert await clean_db.fetchval(types) == ["cost_spike", "idle_resource"]
    await run([], provider_advice=False)
    assert await clean_db.fetchval(types) == ["cost_spike", "idle_resource"]
    await run([])  # the provider answered and no longer reports it
    assert await clean_db.fetchval(types) == ["cost_spike"]


async def test_acceleration_alert_not_repeated(clean_db: Any, account: dict) -> None:
    days = [(TODAY - timedelta(days=i), 60.0 if i <= 7 else 10.0) for i in range(0, 16)]
    await _seed_days(clean_db, account, days, "EC2")
    await refresh_org(account["org_id"])
    await refresh_org(account["org_id"])
    count = "SELECT COUNT(*) FROM alerts WHERE type = 'spend_acceleration'"
    assert await clean_db.fetchval(count) == 1


def test_next_send_uses_this_month_when_still_ahead() -> None:
    now = datetime(2026, 5, 3, 12, tzinfo=UTC)
    assert next_send_at(4, now) == datetime(2026, 5, 4, 9, tzinfo=UTC)
    assert next_send_at(3, now) == datetime(2026, 6, 3, 9, tzinfo=UTC)
    assert next_send_at(1, datetime(2026, 12, 25, tzinfo=UTC)).date() == date(2027, 1, 1)


async def test_scheduled_report_emails_last_month_as_html_and_is_kept(
    client: AsyncClient, auth_headers: dict, clean_db: Any, account: dict
) -> None:
    month = previous_month()
    await _seed_days(clean_db, account, [(month, 321), (TODAY, 999)], "EC2 <b>")
    base = f"/v1/orgs/{account['org_id']}/reports"
    empty = await client.put(f"{base}/", headers=auth_headers, json={"is_active": True})
    assert empty.status_code == 400
    saved = await client.put(
        f"{base}/",
        headers=auth_headers,
        json={"is_active": True, "recipient_emails": ["CFO@example.com"]},
    )
    assert saved.json()["next_send"]
    await clean_db.execute("UPDATE monthly_reports SET next_send = NOW() - INTERVAL '1 minute'")

    # Without a mail service the reason is recorded and shown, not swallowed.
    assert await ReportService.send_due() == 0
    config = (await client.get(f"{base}/", headers=auth_headers)).json()
    assert "Email is not set up" in config["last_error"]

    ses = MagicMock()
    await clean_db.execute("UPDATE monthly_reports SET next_send = NOW() - INTERVAL '1 minute'")
    with patch("src.services.report_service.email_service._ses", ses):
        assert await ReportService.send_due() == 1
        assert await ReportService.send_due() == 0
    raw = ses.send_raw_email.call_args.kwargs
    assert raw["Destinations"] == ["cfo@example.com"]
    message = raw["RawMessage"]["Data"]
    assert b"text/html" in message and b"application/pdf" in message
    assert base64.b64encode(b"%PDF")[:5] in message

    listed = (await client.get(f"{base}/archive", headers=auth_headers)).json()
    assert (listed[0]["month"], listed[0]["total_usd"]) == (month.strftime("%Y-%m"), 321)
    assert listed[0]["emailed_to"] == ["cfo@example.com"]
    stored = await client.get(f"{base}/archive/{listed[0]['month']}", headers=auth_headers)
    html = stored.json()["html"]
    assert "$321" in html and "$999" not in html
    assert "EC2 &lt;b&gt;" in html
    pdf = await client.get(
        f"{base}/archive/{listed[0]['month']}/download.pdf", headers=auth_headers
    )
    assert pdf.content[:4] == b"%PDF"


async def test_each_job_runs_once_per_period(clean_db: Any, account: dict) -> None:
    runs = AsyncMock()
    await scheduler._run_job("demo", "2026-01-01", runs)
    await scheduler._run_job("demo", "2026-01-01", runs)
    await scheduler._run_job("demo", "2026-01-02", runs)
    assert runs.await_count == 2


async def test_scheduler_tick_syncs_and_archives(clean_db: Any, account: dict) -> None:
    connector = _provider([_row(TODAY, 5), _row(previous_month(), 9)])
    noon = datetime(TODAY.year, TODAY.month, 3, 12, tzinfo=UTC)
    with (
        patch("src.workers.sync_worker.get_connector", return_value=connector),
        patch("src.services.recommendation_service.get_connector", return_value=connector),
        patch("src.services.commitment_service.get_connector", return_value=connector),
        patch("src.services.scheduler.utc_now", return_value=noon),
    ):
        await scheduler.run_due_jobs()
        await scheduler.run_due_jobs()
    assert connector.get_cost_and_usage.await_count == 1
    assert await clean_db.fetchval("SELECT total_usd FROM report_archive") == 9
    errors = await clean_db.fetchval("SELECT COUNT(*) FROM job_runs WHERE error IS NOT NULL")
    assert errors == 0


async def test_removed_account_can_be_reconnected(
    client: AsyncClient, auth_headers: dict, clean_db: Any, account: dict
) -> None:
    base = f"/v1/orgs/{account['org_id']}/accounts"
    assert (
        await client.delete(f"{base}/{account['account_id']}", headers=auth_headers)
    ).status_code == 200
    assert await clean_db.fetchval("SELECT credentials_enc FROM cloud_accounts") == ""
    body = {
        "provider": "aws",
        "display_name": "Back again",
        "scope": "account",
        "credentials": {"role_arn": "arn:aws:iam::111122223333:role/Prism", "external_id": "ext"},
    }
    with patch("src.routers.accounts.schedule_sync_or_inline", return_value=("t", "inline")):
        first = await client.post(base, headers=auth_headers, json=body)
        again = await client.post(base, headers=auth_headers, json=body)
    assert first.status_code == 201, first.text
    assert first.json()["id"] == str(account["account_id"])
    assert again.status_code == 409


@pytest.mark.parametrize("provider", ["aws", "azure", "gcp", "snowflake"])
async def test_setup_permissions_for_every_provider(
    client: AsyncClient, auth_headers: dict, owner: dict, provider: str
) -> None:
    res = await client.get(
        f"/v1/orgs/{owner['org_id']}/accounts/setup/{provider}", headers=auth_headers
    )
    assert res.status_code == 200
    code = "\n".join(block["code"] for block in res.json()["blocks"])
    if provider == "aws":
        assert org_external_id(owner["org_id"]) in code
    assert len(code) > 200


async def test_alert_tabs_split_by_state(
    client: AsyncClient, auth_headers: dict, clean_db: Any, account: dict
) -> None:
    await clean_db.execute(
        """
        INSERT INTO alerts (org_id, type, severity, message, acknowledged_at, snoozed_until)
        VALUES ($1, 't', 'info', 'active', NULL, NULL),
               ($1, 't', 'info', 'active', NULL, NOW() - INTERVAL '1 day'),
               ($1, 't', 'info', 'snoozed', NULL, NOW() + INTERVAL '1 day'),
               ($1, 't', 'info', 'acknowledged', NOW(), NOW() + INTERVAL '1 day')
        """,
        account["org_id"],
    )
    for status, total in (("active", 2), ("snoozed", 1), ("acknowledged", 1)):
        res = await client.get(
            f"/v1/orgs/{account['org_id']}/alerts/?status={status}", headers=auth_headers
        )
        body = res.json()
        assert body["pagination"]["total"] == total
        assert {row["message"] for row in body["data"]} == {status}
