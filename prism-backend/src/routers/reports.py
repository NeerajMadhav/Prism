"""Monthly report schedule, branding, stored history, preview, PDF and sending."""

import asyncio
from datetime import date

import asyncpg
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, EmailStr, Field

from src.config.database import get_db
from src.middleware.org_scope import get_org_access
from src.middleware.rate_limit import limiter
from src.middleware.rbac import require_role
from src.services import audit_service as audit
from src.services.branding_service import MAX_LOGO_BYTES, decode_logo, load_brand
from src.services.pdf_service import html_to_pdf
from src.services.report_service import (
    ReportService,
    email_service,
    next_send_at,
    previous_month,
)
from src.types.models import UserContext
from src.utils.date_utils import current_month_start, parse_month, utc_now
from src.utils.errors import AppError

router = APIRouter(prefix="/v1/orgs/{org_id}/reports", tags=["reports"])


class ReportConfigUpdate(BaseModel):
    is_active: bool | None = None
    recipient_emails: list[EmailStr] | None = Field(default=None, max_length=50)
    send_day: int | None = Field(default=None, ge=1, le=28)
    include_recommendations: bool | None = None
    include_finops_scorecard: bool | None = None
    include_commitments: bool | None = None
    include_unit_economics: bool | None = None


class SendReportRequest(BaseModel):
    # Omitted = the recipients saved in the schedule.
    recipient_emails: list[EmailStr] | None = Field(default=None, max_length=50)


class BrandingUpdate(BaseModel):
    # Null or empty uses the organization's name.
    company_name: str | None = Field(default=None, max_length=120)
    # Base64 of a PNG or JPEG. Omitted keeps the current logo, null removes it.
    logo: str | None = Field(default=None, max_length=MAX_LOGO_BYTES * 4 // 3 + 4)


def _serialize(row: asyncpg.Record, email_configured: bool) -> dict:
    return {
        "is_active": row["is_active"],
        "recipient_emails": row["recipient_emails"] or [],
        "send_day": row["send_day"],
        "next_send": row["next_send"].isoformat() if row["next_send"] else None,
        "last_sent": row["last_sent"].isoformat() if row["last_sent"] else None,
        "last_error": row["last_error"],
        "email_configured": email_configured,
        "include_recommendations": row["include_recommendations"],
        "include_finops_scorecard": row["include_finops_scorecard"],
        "include_commitments": row["include_commitments"],
        "include_unit_economics": row["include_unit_economics"],
    }


def _closed_month(month: str) -> date:
    """Parse a path month and require that it has ended."""
    start = parse_month(month)
    if start >= current_month_start():
        raise AppError("Reports are stored once the month has ended", status_code=400)
    return start


async def _pdf_response(html: str, month: str) -> Response:
    try:
        # Rendering is CPU-bound and can take seconds; do not stall other requests.
        pdf = await asyncio.to_thread(html_to_pdf, html)
    except RuntimeError as exc:
        raise AppError(str(exc), status_code=503, code="pdf_unavailable") from exc
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="cloud-cost-report-{month}.pdf"'},
    )


@router.get("/")
async def get_report_config(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await db.execute(
        "INSERT INTO monthly_reports (org_id) VALUES ($1) ON CONFLICT DO NOTHING", org["id"]
    )
    row = await db.fetchrow("SELECT * FROM monthly_reports WHERE org_id = $1", org["id"])
    mail = await email_service.for_org(db, org["id"])
    return _serialize(row, mail.configured)  # type: ignore[arg-type]


@router.put("/")
async def update_report_config(
    body: ReportConfigUpdate,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    async with db.transaction():
        row = await db.fetchrow(
            """
            INSERT INTO monthly_reports (
              org_id, is_active, recipient_emails, send_day,
              include_recommendations, include_finops_scorecard, include_commitments,
              include_unit_economics
            ) VALUES ($1, COALESCE($2,FALSE), COALESCE($3::text[], '{}'::text[]), COALESCE($4,1),
              COALESCE($5,TRUE), COALESCE($6,TRUE), COALESCE($7,TRUE), COALESCE($8,FALSE))
            ON CONFLICT (org_id) DO UPDATE SET
              is_active = COALESCE($2, monthly_reports.is_active),
              recipient_emails = COALESCE($3::text[], monthly_reports.recipient_emails),
              send_day = COALESCE($4, monthly_reports.send_day),
              include_recommendations = COALESCE($5, monthly_reports.include_recommendations),
              include_finops_scorecard = COALESCE($6, monthly_reports.include_finops_scorecard),
              include_commitments = COALESCE($7, monthly_reports.include_commitments),
              include_unit_economics = COALESCE($8, monthly_reports.include_unit_economics)
            RETURNING *
            """,
            org["id"],
            body.is_active,
            None
            if body.recipient_emails is None
            else sorted({str(e).lower() for e in body.recipient_emails}),
            body.send_day,
            body.include_recommendations,
            body.include_finops_scorecard,
            body.include_commitments,
            body.include_unit_economics,
        )
        if row["is_active"] and not row["recipient_emails"]:
            raise AppError("Add at least one recipient before turning on sending", status_code=400)
        # Always derived from the saved row, so turning it on without touching the day works too.
        row = await db.fetchrow(
            "UPDATE monthly_reports SET next_send = $2, last_error = NULL WHERE org_id = $1 RETURNING *",
            org["id"],
            next_send_at(row["send_day"], utc_now()) if row["is_active"] else None,
        )
    await audit.record(db, org["id"], "report.schedule_updated", detail="on" if row["is_active"] else "off", user=user)
    mail = await email_service.for_org(db, org["id"])
    return _serialize(row, mail.configured)  # type: ignore[arg-type]


@router.get("/branding")
async def get_branding(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    brand = await load_brand(db, org["id"])
    return {"company_name": brand.name, "logo": brand.logo_url}


@router.put("/branding")
@limiter.limit("30/hour")
async def update_branding(
    request: Request,
    body: BrandingUpdate,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Company name and logo on every report, stored ones included."""
    logo = await decode_logo(body.logo) if body.logo else None
    await db.execute(
        """
        INSERT INTO report_branding (org_id, company_name, logo) VALUES ($1, $2, $3)
        ON CONFLICT (org_id) DO UPDATE SET
          company_name = EXCLUDED.company_name,
          logo = CASE WHEN $4 THEN EXCLUDED.logo ELSE report_branding.logo END,
          updated_at = NOW()
        """,
        org["id"],
        " ".join((body.company_name or "").split()) or None,
        logo,
        "logo" in body.model_fields_set,
    )
    await audit.record(db, org["id"], "report.branding_updated", user=user)
    brand = await load_brand(db, org["id"])
    return {"company_name": brand.name, "logo": brand.logo_url}


@router.get("/preview")
async def preview_report(
    month: str | None = Query(default=None),
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Live report for any month; defaults to the current month so far."""
    return await ReportService.build_html(db, org["id"], parse_month(month))


@router.get("/preview.html", response_class=HTMLResponse)
async def preview_report_html(
    month: str | None = Query(default=None),
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> HTMLResponse:
    built = await ReportService.build_html(db, org["id"], parse_month(month))
    return HTMLResponse(content=built["html"])


@router.get("/download.pdf")
@limiter.limit("30/minute")
async def download_report_pdf(
    request: Request,
    month: str | None = Query(default=None),
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> Response:
    built = await ReportService.build_html(db, org["id"], parse_month(month))
    return await _pdf_response(built["html"], built["month"][:7])


@router.get("/archive")
async def list_archive(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    """Stored monthly reports, newest first."""
    rows = await db.fetch(
        """
        SELECT month, total_usd, generated_at, emailed_at, emailed_to FROM report_archive
        WHERE org_id = $1 ORDER BY month DESC
        """,
        org["id"],
    )
    return [
        {
            "month": r["month"].strftime("%Y-%m"),
            "month_label": r["month"].strftime("%B %Y"),
            "total_usd": float(r["total_usd"]),
            "generated_at": r["generated_at"].isoformat(),
            "emailed_at": r["emailed_at"].isoformat() if r["emailed_at"] else None,
            "emailed_to": r["emailed_to"],
        }
        for r in rows
    ]


@router.post("/archive/{month}")
@limiter.limit("20/hour")
async def generate_archive(
    request: Request,
    month: str,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Store (or refresh, if not emailed yet) the report for a past month."""
    row = await ReportService.archive_month(db, org["id"], _closed_month(month), refresh=True)
    if row is None:
        raise AppError("There is no cost data for that month", status_code=404)
    return {"month": month, "total_usd": float(row["total_usd"])}


async def _stored(db: asyncpg.Connection, org: dict, month: str) -> str:
    html = await ReportService.stored_html(db, org["id"], parse_month(month))
    if html is None:
        raise AppError("Report not found", status_code=404)
    return html


@router.get("/archive/{month}")
async def get_archive(
    month: str,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    return {"month": month, "html": await _stored(db, org, month)}


@router.get("/archive/{month}/download.pdf")
@limiter.limit("30/minute")
async def download_archive_pdf(
    request: Request,
    month: str,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> Response:
    return await _pdf_response(await _stored(db, org, month), month)


async def _send(
    db: asyncpg.Connection, org_id: object, month: date, body: SendReportRequest | None
) -> dict:
    if body and body.recipient_emails:
        recipients = [str(e).lower() for e in body.recipient_emails]
    else:
        saved = await db.fetchval(
            "SELECT recipient_emails FROM monthly_reports WHERE org_id = $1", org_id
        )
        recipients = list(saved or [])
    error = await ReportService.send(db, org_id, month, recipients)  # type: ignore[arg-type]
    if error:
        raise AppError(error, status_code=422, code="report_not_sent")
    people = "1 recipient" if len(recipients) == 1 else f"{len(recipients)} recipients"
    return {"message": f"{month.strftime('%B %Y')} report sent to {people}"}


@router.post("/archive/{month}/send")
@limiter.limit("10/hour")
async def send_archive(
    request: Request,
    month: str,
    body: SendReportRequest | None = None,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await audit.record(db, org["id"], "report.send_requested", target=month, user=user)
    return await _send(db, org["id"], _closed_month(month), body)


@router.post("/send-now")
@limiter.limit("10/hour")
async def send_now(
    request: Request,
    body: SendReportRequest | None = None,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Send the last completed month's report right away."""
    await audit.record(db, org["id"], "report.send_requested", target="last month", user=user)
    return await _send(db, org["id"], previous_month(), body)
