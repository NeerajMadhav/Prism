"""Like-for-like comparisons, forecasts and branded reports against a real database."""

import base64
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image

from src.services.forecast_service import ForecastService
from src.services.report_service import ReportService, previous_month
from src.utils.date_utils import days_in_month, to_utc_day

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 5, 20, 12, tzinfo=UTC)
MAY, APRIL = NOW.date().replace(day=1), NOW.date().replace(month=4, day=1)


def _png(size: tuple[int, int] = (400, 100), color: str = "navy") -> str:
    out = BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


async def _seed(db: Any, org: Any, account: Any, provider: str, start: Any, days: int, usd: float) -> None:
    await db.executemany(
        """
        INSERT INTO cost_records (org_id, account_id, provider, time, service, region,
          cost_usd, cost_unblended_usd, cost_amortized_usd)
        VALUES ($1, $2, $3, $4, $3 || ' compute', 'us', $5, $5, $5)
        """,
        [(org, account, provider, to_utc_day(start + timedelta(days=i)), usd) for i in range(days)],
    )


@pytest.fixture
async def two_speeds(clean_db: Any, seeded_costs: dict) -> dict:
    """AWS is 2 days behind, Snowflake 4. Both cost the same every day as the month before."""
    org, aws = seeded_costs["org_id"], seeded_costs["account_id"]
    await clean_db.execute("DELETE FROM cost_records")
    await clean_db.execute("UPDATE cloud_accounts SET last_sync = $1", NOW)
    snow = await clean_db.fetchval(
        """
        INSERT INTO cloud_accounts (org_id, group_id, provider, account_id, display_name,
          scope, credentials_enc, last_sync)
        SELECT org_id, group_id, 'snowflake', 'ORG-SNOW', 'Warehouse', scope, 'x', $1
        FROM cloud_accounts WHERE id = $2 RETURNING id
        """,
        NOW,
        aws,
    )
    for account, provider, days in ((aws, "aws", 19), (snow, "snowflake", 17)):
        await _seed(clean_db, org, account, provider, APRIL, 30, 10)
        await _seed(clean_db, org, account, provider, MAY, days, 10)
    return {"org_id": org, "aws": aws, "snowflake": snow}


async def test_different_delays_do_not_look_like_a_saving(
    client: AsyncClient, auth_headers: dict, two_speeds: dict
) -> None:
    base = f"/v1/orgs/{two_speeds['org_id']}/costs"
    data = (await client.get(f"{base}?month=2026-05", headers=auth_headers)).json()
    assert data["total_usd"] == 360  # everything received
    # AWS is complete through the 18th, Snowflake through the 16th.
    assert (data["comparable_usd"], data["prev_month_total_usd"]) == (340, 340)
    assert data["change_pct"] == 0
    assert [(f["provider"], f["complete_through"]) for f in data["freshness"]] == [
        ("aws", "2026-05-18"),
        ("snowflake", "2026-05-16"),
    ]
    for view in ("by-service", "by-account"):
        rows = (await client.get(f"{base}/{view}?month=2026-05", headers=auth_headers)).json()
        rows = rows["data"] if isinstance(rows, dict) else rows
        assert [r["change_pct"] for r in rows] == [0, 0]
    days = (await client.get(f"{base}/by-day?month=2026-05", headers=auth_headers)).json()["days"]
    pending = {d["date"][-2:]: d["pending"] for d in days}
    assert pending["16"] == []
    assert pending["17"] == ["snowflake"]
    assert pending["19"] == ["aws", "snowflake"]


async def test_forecast_uses_complete_days_of_each_account(
    clean_db: Any, two_speeds: dict
) -> None:
    org = two_speeds["org_id"]
    query = "SELECT provider, projected_total FROM spend_forecasts ORDER BY provider"

    async def forecast() -> dict[str, float]:
        async with clean_db.acquire() as db:
            with patch("src.services.forecast_service.current_month_start", return_value=MAY):
                await ForecastService.compute_for_org(db, org)
        return {r["provider"]: round(float(r["projected_total"]), 2) for r in await clean_db.fetch(query)}

    # The last received day is only half there; that must not lower the forecast.
    await clean_db.execute(
        "UPDATE cost_records SET cost_usd = 1 WHERE time IN ('2026-05-19Z', '2026-05-17Z')"
        " AND (provider = 'aws') = (time = '2026-05-19Z')"
    )
    month_end = 10.0 * days_in_month(MAY)
    assert await forecast() == {"aws": month_end, "snowflake": month_end}
    # A disconnected account keeps what it spent and is not projected to month end.
    await clean_db.execute(
        "UPDATE cloud_accounts SET is_active = FALSE WHERE id = $1", two_speeds["snowflake"]
    )
    await clean_db.execute(
        """
        INSERT INTO cloud_accounts (org_id, group_id, provider, account_id, display_name,
          scope, credentials_enc)
        SELECT org_id, group_id, 'snowflake', 'NEW', 'New', scope, 'x' FROM cloud_accounts LIMIT 1
        """
    )
    async with clean_db.acquire() as db:
        from src.services.forecast_service import _outlook
        from src.services.freshness import Freshness

        outlook = await _outlook(db, org, await Freshness.load(db, org), "snowflake", MAY)
    assert outlook is not None and float(outlook.projected) == 161


async def test_scheduled_report_waits_for_late_providers(clean_db: Any, two_speeds: dict) -> None:
    org = two_speeds["org_id"]
    await clean_db.execute(
        """
        INSERT INTO monthly_reports (org_id, is_active, recipient_emails, send_day, next_send)
        VALUES ($1, TRUE, '{a@example.com}', 1, '2026-05-01Z')
        """,
        org,
    )
    due = "UPDATE monthly_reports SET next_send = '2026-05-01Z'"
    ses = MagicMock()
    # On 2 May, Snowflake has only confirmed April through the 28th.
    await clean_db.execute("DELETE FROM cost_records WHERE time >= '2026-05-01Z'")
    await clean_db.execute("UPDATE cloud_accounts SET last_sync = '2026-05-02T09:00Z'")
    with (
        patch("src.services.report_service.email_service._ses", ses),
        patch("src.services.report_service.previous_month", return_value=APRIL),
        patch("src.services.report_service.utc_now") as now,
    ):
        now.return_value = datetime(2026, 5, 2, 10, tzinfo=UTC)
        assert await ReportService.send_due() == 0
        ses.send_raw_email.assert_not_called()
        # A broken connection must not hold the report back forever.
        await clean_db.execute(due)
        now.return_value = datetime(2026, 5, 7, 10, tzinfo=UTC)
        assert await ReportService.send_due() == 1
    assert "Not final yet" in await clean_db.fetchval("SELECT html FROM report_archive")


async def test_branding_is_on_every_report_and_in_the_email(
    client: AsyncClient, auth_headers: dict, clean_db: Any, two_speeds: dict
) -> None:
    org = two_speeds["org_id"]
    base = f"/v1/orgs/{org}/reports"
    await clean_db.execute("DELETE FROM cost_records")
    await _seed(clean_db, org, two_speeds["aws"], "aws", previous_month(), 5, 10)
    month = previous_month().strftime("%Y-%m")
    await client.post(f"{base}/archive/{month}", headers=auth_headers)

    saved = await client.put(
        f"{base}/branding", headers=auth_headers, json={"company_name": " Acme  Corp ", "logo": _png()}
    )
    assert saved.status_code == 200
    assert saved.json()["company_name"] == "Acme Corp"
    assert saved.json()["logo"].startswith("data:image/png;base64,")
    # Stored before the logo existed, shown with it.
    html = (await client.get(f"{base}/archive/{month}", headers=auth_headers)).json()["html"]
    assert "Acme Corp" in html and 'src="data:image/png;base64,' in html and 'height="45"' in html
    pdf = await client.get(f"{base}/archive/{month}/download.pdf", headers=auth_headers)
    assert pdf.content[:4] == b"%PDF" and b"/Image" in pdf.content

    ses = MagicMock()
    with patch("src.services.report_service.email_service._ses", ses):
        sent = await client.post(
            f"{base}/archive/{month}/send",
            headers=auth_headers,
            json={"recipient_emails": ["cfo@example.com"]},
        )
    assert sent.status_code == 200, sent.text
    message = ses.send_raw_email.call_args.kwargs["RawMessage"]["Data"]
    assert b"Content-ID: <picture1>" in message and b"cid:picture1" in message
    assert b"Subject: Acme Corp: cloud cost report" in message

    # Changing only the name keeps the logo; null removes it; no name falls back to the workspace.
    renamed = await client.put(
        f"{base}/branding", headers=auth_headers, json={"company_name": "Acme"}
    )
    assert renamed.json()["logo"]
    cleared = await client.put(
        f"{base}/branding", headers=auth_headers, json={"company_name": "", "logo": None}
    )
    assert cleared.json()["logo"] is None and cleared.json()["company_name"]


@pytest.mark.parametrize(
    "logo",
    [
        "not base64!",
        base64.b64encode(b"<svg onload='alert(1)'/>").decode(),
        base64.b64encode(b"\x89PNG\r\n\x1a\n broken").decode(),
        base64.b64encode(b"x" * 500_001).decode(),
    ],
)
async def test_bad_logos_are_refused(
    client: AsyncClient, auth_headers: dict, seeded_costs: dict, logo: str
) -> None:
    res = await client.put(
        f"/v1/orgs/{seeded_costs['org_id']}/reports/branding",
        headers=auth_headers,
        json={"company_name": "Acme", "logo": logo},
    )
    assert res.status_code == 400, res.text
