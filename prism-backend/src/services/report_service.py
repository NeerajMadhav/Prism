"""Monthly FinOps reports: gather the numbers, store, and email.

Life of a report: the scheduler stores one per completed month in `report_archive` and keeps
it current while providers still restate that month. On the org's send day it is emailed, or as
soon after that as every provider has reported the whole month; from then on the stored numbers
are frozen, so they always match what people received.
How it looks is in `report_html.py`, the company name and logo in `branding_service.py`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from src.config.database import get_pool
from src.services.alert_service import cap_spend
from src.services.branding_service import BRAND_MARK, apply_brand, load_brand
from src.services.connectors.registry import provider_label
from src.services.email_service import EmailService
from src.services.freshness import Freshness, compare
from src.services.llm_service import LLMService
from src.services.pdf_service import html_to_pdf
from src.services.report_html import Line, ReportData, plain_text, render
from src.services.scorecard_service import ScorecardService
from src.utils.date_utils import current_month_start, next_month_start, utc_now
from src.utils.logger import get_logger
from src.ws.ws_manager import emit_event

logger = get_logger(__name__)
email_service = EmailService()

SEND_HOUR_UTC = 9
RETRY_AFTER = timedelta(hours=1)
# A scheduled report waits until every provider has reported last month, but not beyond this day:
# one broken connection must not hold it back forever. The report then says what is missing.
SEND_ANYWAY_DAY = 7
TREND_MONTHS = 6
COMMITMENT_ENDS_SOON = timedelta(days=90)
COMMITMENT_LOW_USE_PCT = 80


def previous_month(ref: date | None = None) -> date:
    """First day of the month before `ref` (default today)."""
    return current_month_start(current_month_start(ref) - timedelta(days=1))


def next_send_at(send_day: int, after: datetime) -> datetime:
    """The first send slot strictly after `after`."""
    month = current_month_start(after.date())
    slot = datetime(month.year, month.month, send_day, SEND_HOUR_UTC, tzinfo=UTC)
    if slot <= after:
        month = next_month_start(month)
        slot = datetime(month.year, month.month, send_day, SEND_HOUR_UTC, tzinfo=UTC)
    return slot


class ReportService:
    """Build, archive and send monthly reports."""

    @staticmethod
    async def build(conn: Any, org_id: UUID, month: date | None = None) -> dict[str, Any]:
        """The report for `month` (default: the current month so far), without the brand."""
        start = month or current_month_start()
        data = await _collect(conn, org_id, start)
        return {
            "html": render(data, utc_now().strftime("%d %B %Y").lstrip("0")),
            "text": plain_text(data),
            "month": start.isoformat(),
            "total_usd": data.total,
        }

    @staticmethod
    async def build_html(conn: Any, org_id: UUID, month: date | None = None) -> dict[str, Any]:
        """The report ready to show, with the company's name and logo."""
        built = await ReportService.build(conn, org_id, month)
        return {**built, "html": apply_brand(built["html"], await load_brand(conn, org_id))}

    @staticmethod
    async def stored_html(conn: Any, org_id: UUID, month: date) -> str | None:
        """A stored report with the current brand; None when there is none."""
        row = await conn.fetchrow(
            "SELECT html, emailed_at FROM report_archive WHERE org_id = $1 AND month = $2",
            org_id,
            month,
        )
        if row and BRAND_MARK not in row["html"] and not row["emailed_at"]:
            # Stored by a version without branding, and nobody has received it yet.
            row = await ReportService.archive_month(conn, org_id, month, refresh=True)
        return apply_brand(row["html"], await load_brand(conn, org_id)) if row else None

    @staticmethod
    async def archive_month(
        conn: Any, org_id: UUID, month: date, *, refresh: bool = False
    ) -> Any | None:
        """Return the stored report for a completed month, creating or refreshing it.

        None when the org has no cost data for that month.
        """
        stored = await conn.fetchrow(
            "SELECT * FROM report_archive WHERE org_id = $1 AND month = $2", org_id, month
        )
        if stored and (stored["emailed_at"] or not refresh):
            return stored
        has_data = await conn.fetchval(
            """
            SELECT 1 FROM cost_records
            WHERE org_id = $1 AND time >= $2::date AND time < $3::date LIMIT 1
            """,
            org_id,
            month,
            next_month_start(month),
        )
        if not has_data:
            return stored
        built = await ReportService.build(conn, org_id, month)
        row = await conn.fetchrow(
            """
            INSERT INTO report_archive (org_id, month, html, body_text, total_usd)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (org_id, month) DO UPDATE SET
              html = EXCLUDED.html, body_text = EXCLUDED.body_text,
              total_usd = EXCLUDED.total_usd, generated_at = NOW()
            RETURNING *
            """,
            org_id,
            month,
            built["html"],
            built["text"],
            built["total_usd"],
        )
        await emit_event(str(org_id), "report.ready", {"month": month.strftime("%Y-%m")})
        return row

    @staticmethod
    async def send(conn: Any, org_id: UUID, month: date, recipients: list[str]) -> str | None:
        """Email a completed month's report. Returns None on success, else why it failed."""
        if not recipients:
            return "Add at least one recipient first."
        mail = await email_service.for_org(conn, org_id)
        if not mail.configured:
            return "Email is not set up. An admin can connect a mailbox in Settings > Email."
        # Refresh first: a report that was never emailed may predate the final numbers.
        report = await ReportService.archive_month(conn, org_id, month, refresh=True)
        label = month.strftime("%B %Y")
        if report is None:
            return f"There is no cost data for {label}."
        brand = await load_brand(conn, org_id)
        html = apply_brand(report["html"], brand)
        pdf: bytes | None = None
        try:
            pdf = await asyncio.to_thread(html_to_pdf, html)
        except Exception as exc:
            # The email body is the full report, so a PDF problem should not stop it.
            logger.warning("report_pdf_skipped", org_id=str(org_id), error=str(exc))
        sent = await asyncio.to_thread(
            mail.send_monthly_report,
            recipients,
            brand.name,
            label,
            html,
            f"{brand.name}\n\n{report['body_text']}",
            pdf_bytes=pdf,
        )
        if not sent:
            return "The mail service rejected the message. Check Settings > Email."
        await conn.execute(
            """
            UPDATE report_archive SET emailed_at = NOW(), emailed_to = $3
            WHERE org_id = $1 AND month = $2
            """,
            org_id,
            month,
            recipients,
        )
        await conn.execute(
            "UPDATE monthly_reports SET last_sent = NOW(), last_error = NULL WHERE org_id = $1",
            org_id,
        )
        logger.info("report_sent", org_id=str(org_id), month=label, recipients=len(recipients))
        return None

    @staticmethod
    async def send_due() -> int:
        """Email every scheduled report whose send time has passed; failures retry hourly."""
        now = utc_now()
        async with get_pool().acquire() as conn:
            # Moving next_send first makes this the claim: a second process finds nothing due.
            due = await conn.fetch(
                """
                UPDATE monthly_reports SET next_send = $2
                WHERE is_active = TRUE AND next_send <= $1 RETURNING *
                """,
                now,
                now + RETRY_AFTER,
            )
        sent = 0
        for config in due:
            org_id = config["org_id"]
            async with get_pool().acquire() as conn:
                if now.day < SEND_ANYWAY_DAY and (await Freshness.load(conn, org_id)).unfinished(
                    current_month_start(now.date())
                ):
                    # Final numbers a day later beat wrong ones on time. Checked again in an hour.
                    logger.info("report_waits_for_costs", org_id=str(org_id))
                    continue
                try:
                    error = await ReportService.send(
                        conn, org_id, previous_month(), list(config["recipient_emails"])
                    )
                except Exception as exc:
                    logger.exception("scheduled_report_failed", org_id=str(org_id))
                    error = str(exc)[:300]
                if error:
                    await conn.execute(
                        "UPDATE monthly_reports SET last_error = $2 WHERE org_id = $1", org_id, error
                    )
                    continue
                await conn.execute(
                    "UPDATE monthly_reports SET next_send = $2 WHERE org_id = $1",
                    org_id,
                    next_send_at(config["send_day"], now),
                )
                sent += 1
        return sent


async def _collect(conn: Any, org_id: UUID, start: date) -> ReportData:
    """Everything the report shows for the month that begins at `start`."""
    end = next_month_start(start)
    config = await conn.fetchrow("SELECT * FROM monthly_reports WHERE org_id = $1", org_id)

    def wants(column: str, default: bool) -> bool:
        return default if config is None else bool(config[column])

    freshness = await Freshness.load(conn, org_id)
    names = {
        r["id"]: r["display_name"]
        for r in await conn.fetch(
            "SELECT id, display_name FROM cloud_accounts WHERE org_id = $1", org_id
        )
    }

    async def lines(keys: str, name: Callable[[Any], str]) -> list[Line]:
        rows = await compare(conn, org_id, freshness, start, end, keys=keys)
        return [
            Line(
                name(r),
                float(r["total"]),
                float(r["comparable"]),
                float(r["previous"]),
                r["provider"],
            )
            for r in rows
        ]

    providers = await lines("provider", lambda r: provider_label(r["provider"]))
    accounts = await lines("provider, account_id", lambda r: names[r["account_id"]])
    data = ReportData(
        month=start,
        previous=previous_month(start),
        running=start == current_month_start(),
        total=sum(p.total for p in providers),
        now=sum(p.now for p in providers),
        before=sum(p.before for p in providers),
        unfinished=freshness.unfinished(end),
        providers=[p for p in providers if p.total],
        # Kept with a total of zero: a service that stopped can be the reason for a saving.
        services=await lines("provider, service", lambda r: r["service"]),
        accounts=[a for a in accounts if a.total],
        trend=await _trend(conn, org_id, start, end),
        budgets=await _budgets(conn, org_id, start),
    )
    if wants("include_recommendations", True):
        data.actions, data.savings = await _actions(conn, org_id)
    if wants("include_commitments", True):
        data.commitments = await _commitments(conn, org_id)
    if wants("include_unit_economics", False):
        data.units = await _units(conn, org_id, start, end, data.total)
    if wants("include_finops_scorecard", True):
        data.score = await ScorecardService.compute(conn, org_id, use_cache=False)
    llm = await LLMService.for_org(conn, org_id)
    if llm and llm.can_call():
        data.narrative = (
            await llm.complete(
                "Write two or three plain sentences for a monthly cloud cost report, for a "
                "reader who is not technical. Use only the figures given.",
                plain_text(data),
                max_tokens=400,
            )
            or ""
        )
    return data


async def _trend(conn: Any, org_id: UUID, start: date, end: date) -> list[tuple[date, float]]:
    """The last months up to this one. The first month with costs is often only partly covered."""
    first = start
    for _ in range(TREND_MONTHS - 1):
        first = previous_month(first)
    rows = await conn.fetch(
        """
        SELECT date_trunc('month', time AT TIME ZONE 'UTC')::date AS month, SUM(cost_usd) AS total
        FROM cost_records WHERE org_id = $1 AND time >= $2::date AND time < $3::date
        GROUP BY 1 ORDER BY 1
        """,
        org_id,
        first,
        end,
    )
    return [(r["month"], float(r["total"])) for r in rows]


async def _budgets(conn: Any, org_id: UUID, month: date) -> list[dict[str, Any]]:
    caps = await conn.fetch(
        """
        SELECT * FROM budget_caps
        WHERE org_id = $1 AND is_active = TRUE AND deleted_at IS NULL AND cap_amount > 0
        """,
        org_id,
    )
    rows = []
    for cap in caps:
        spent, limit = await cap_spend(conn, org_id, cap, month), float(cap["cap_amount"])
        rows.append(
            {"name": cap["name"], "spent": spent, "limit": limit, "pct": spent / limit * 100}
        )
    return sorted(rows, key=lambda b: -b["pct"])


async def _actions(conn: Any, org_id: UUID) -> tuple[list[dict[str, Any]], float]:
    """The five open recommendations that save most, and the total of all of them."""
    recs = await conn.fetch(
        """
        SELECT title, savings_usd, SUM(savings_usd) OVER () AS total
        FROM recommendations WHERE org_id = $1 AND status = 'open' AND savings_usd > 0
        ORDER BY savings_usd DESC LIMIT 5
        """,
        org_id,
    )
    actions = [{"title": r["title"], "savings": float(r["savings_usd"])} for r in recs]
    return actions, float(recs[0]["total"]) if recs else 0.0


async def _commitments(conn: Any, org_id: UUID) -> list[dict[str, Any]]:
    """Only commitments that need a decision: ending soon, or paid for but not used."""
    rows = await conn.fetch(
        """
        SELECT * FROM commitment_records
        WHERE org_id = $1 AND status <> 'expired' AND (end_date <= $2 OR utilization_pct < $3)
        ORDER BY end_date NULLS LAST LIMIT 10
        """,
        org_id,
        utc_now().date() + COMMITMENT_ENDS_SOON,
        COMMITMENT_LOW_USE_PCT,
    )
    return [
        {
            "name": f"{r['commitment_type'].replace('_', ' ').capitalize()} {r['resource_type'] or ''}",
            "cost": float(r["monthly_cost"] or 0),
            "used": None if r["utilization_pct"] is None else float(r["utilization_pct"]),
            "ends": r["end_date"],
        }
        for r in rows
    ]


async def _units(
    conn: Any, org_id: UUID, start: date, end: date, total: float
) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT m.name, m.unit, SUM(v.value) AS units
        FROM business_metrics m
        JOIN business_metric_values v ON v.metric_id = m.id AND v.date >= $2 AND v.date < $3
        WHERE m.org_id = $1 AND m.is_active = TRUE GROUP BY m.id HAVING SUM(v.value) > 0
        ORDER BY m.name
        """,
        org_id,
        start,
        end,
    )
    return [
        {
            "name": r["name"],
            "amount": f"{float(r['units']):,.0f} {r['unit']}",
            "each": f"${total / float(r['units']):,.4f}",
        }
        for r in rows
    ]
