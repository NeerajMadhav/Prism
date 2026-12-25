"""Business metrics and unit economics routes."""

from datetime import date, timedelta
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from src.config.database import get_db
from src.middleware.org_scope import get_org_access
from src.middleware.rbac import require_role
from src.services import audit_service as audit
from src.types.models import UserContext
from src.utils.date_utils import parse_month, utc_now
from src.utils.errors import AppError

router = APIRouter(prefix="/v1/orgs/{org_id}/metrics", tags=["business-metrics"])


class MetricCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    source: str = Field(default="manual", max_length=50)
    unit: str = Field(min_length=1, max_length=50)


class MetricUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=50)


class MetricValue(BaseModel):
    date: date
    value: float = Field(ge=0, le=1e15, allow_inf_nan=False)


class MetricValuesIngest(BaseModel):
    values: list[MetricValue] = Field(min_length=1, max_length=1000)


async def _own_metric(db: asyncpg.Connection, metric_id: UUID, org_id: UUID) -> str:
    """Name of the metric, or 404. Values must never be written to another org's metric."""
    name = await db.fetchval(
        "SELECT name FROM business_metrics WHERE id = $1 AND org_id = $2 AND is_active = TRUE",
        metric_id,
        org_id,
    )
    if name is None:
        raise AppError("Metric not found", status_code=404)
    return name


@router.get("/")
async def list_metrics(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    rows = await db.fetch(
        "SELECT * FROM business_metrics WHERE org_id = $1 AND is_active = TRUE ORDER BY name",
        org["id"],
    )
    return [
        {
            "id": str(r["id"]),
            "name": r["name"],
            "source": r["source"],
            "unit": r["unit"],
        }
        for r in rows
    ]


@router.post("/", status_code=201)
async def create_metric(
    body: MetricCreate,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    # A deleted metric keeps its row, so its name is free again and its numbers come back.
    row = await db.fetchrow(
        """
        INSERT INTO business_metrics (org_id, name, source, unit)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (org_id, name) DO UPDATE SET
          unit = EXCLUDED.unit, source = EXCLUDED.source, is_active = TRUE
        WHERE business_metrics.is_active = FALSE
        RETURNING *
        """,
        org["id"],
        body.name,
        body.source,
        body.unit,
    )
    if row is None:
        raise AppError("Metric name already exists", status_code=409)
    await audit.record(db, org["id"], "metric.created", target=row["name"], user=user)
    return {"id": str(row["id"]), "name": row["name"], "source": row["source"], "unit": row["unit"]}


@router.put("/{metric_id}")
async def update_metric(
    metric_id: UUID,
    body: MetricUpdate,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await _own_metric(db, metric_id, org["id"])
    try:
        row = await db.fetchrow(
            """
            UPDATE business_metrics SET name = $3, unit = $4
            WHERE id = $1 AND org_id = $2 RETURNING *
            """,
            metric_id,
            org["id"],
            body.name,
            body.unit,
        )
    except asyncpg.UniqueViolationError as exc:
        raise AppError("Metric name already exists", status_code=409) from exc
    await audit.record(db, org["id"], "metric.updated", target=row["name"], user=user)
    return {"id": str(row["id"]), "name": row["name"], "source": row["source"], "unit": row["unit"]}


@router.delete("/{metric_id}")
async def delete_metric(
    metric_id: UUID,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    name = await _own_metric(db, metric_id, org["id"])
    await db.execute(
        "UPDATE business_metrics SET is_active = FALSE WHERE id = $1 AND org_id = $2",
        metric_id,
        org["id"],
    )
    await audit.record(db, org["id"], "metric.deleted", target=name, user=user)
    return {"message": "Metric deleted"}


@router.post("/{metric_id}/values")
async def ingest_values(
    metric_id: UUID,
    body: MetricValuesIngest,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await _own_metric(db, metric_id, org["id"])
    await db.executemany(
        """
        INSERT INTO business_metric_values (metric_id, org_id, date, value)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (metric_id, date) DO UPDATE SET value = EXCLUDED.value
        """,
        [(metric_id, org["id"], entry.date, entry.value) for entry in body.values],
    )
    return {"message": f"Ingested {len(body.values)} values"}


@router.delete("/{metric_id}/values/{day}")
async def delete_value(
    metric_id: UUID,
    day: date,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await _own_metric(db, metric_id, org["id"])
    await db.execute(
        "DELETE FROM business_metric_values WHERE metric_id = $1 AND org_id = $2 AND date = $3",
        metric_id,
        org["id"],
        day,
    )
    return {"message": "Value deleted"}


@router.get("/{metric_id}/values")
async def metric_values(
    metric_id: UUID,
    days: int = Query(default=30, ge=1, le=366),
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    since = utc_now().date() - timedelta(days=days)
    rows = await db.fetch(
        """
        SELECT date, value FROM business_metric_values
        WHERE metric_id = $1 AND org_id = $2 AND date >= $3
        ORDER BY date
        """,
        metric_id,
        org["id"],
        since,
    )
    return [{"date": r["date"].isoformat(), "value": float(r["value"])} for r in rows]


@router.get("/unit-economics")
async def unit_economics(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    month_start = parse_month(request.query_params.get("month"))
    # Not cached: people check the result right after they enter a number.
    metrics = await db.fetch(
        """
        SELECT m.id, m.name, m.unit, COALESCE(SUM(v.value), 0) AS total
        FROM business_metrics m
        LEFT JOIN business_metric_values v
          ON v.metric_id = m.id AND v.date >= $2 AND v.date < $2::date + INTERVAL '1 month'
        WHERE m.org_id = $1 AND m.is_active = TRUE
        GROUP BY m.id ORDER BY m.name
        """,
        org["id"],
        month_start,
    )
    cloud_total = float(
        await db.fetchval(
            """
            SELECT COALESCE(SUM(cost_usd), 0) FROM cost_records
            WHERE org_id = $1 AND time >= $2::date AND time < $2::date + INTERVAL '1 month'
            """,
            org["id"],
            month_start,
        )
    )
    return [
        {
            "metric_id": str(metric["id"]),
            "metric_name": metric["name"],
            "unit": metric["unit"],
            "metric_total": float(metric["total"]),
            "cloud_total": cloud_total,
            "cost_per_unit": cloud_total / float(metric["total"]) if metric["total"] else None,
        }
        for metric in metrics
    ]
