"""Cost views for one month: totals, days, services, accounts, tags, and a CSV export.

Every view takes the same filters (`CostScope`), so a chart and the table under it always
describe the same rows. Results are cached in Redis for five minutes and dropped after a sync.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from src.config.database import get_db
from src.config.redis_client import redis_get, redis_set
from src.middleware.org_scope import get_org_access
from src.middleware.rate_limit import limiter
from src.middleware.rbac import require_role
from src.services.connectors.registry import provider_label
from src.services.freshness import Freshness, change_pct, compare, delay_of
from src.types.models import Provider
from src.utils.date_utils import iter_days, next_month_start, parse_month, utc_now
from src.utils.pagination import get_pagination, paginated_response

router = APIRouter(
    prefix="/v1/orgs/{org_id}/costs",
    tags=["costs"],
    dependencies=[Depends(require_role("viewer"))],
)

CACHE_TTL = 300

# All providers store one UTC calendar-day bucket per service/region.
_DAY_BASIS = "UTC calendar day (00:00 UTC)"
_GRANULARITY = "day"
_COLUMNS = {"unblended": "cost_unblended_usd", "amortized": "cost_amortized_usd"}

# $1 org, $2 from, $3 to (exclusive), $4 provider or null, $5 account or null.
_WHERE = """
  org_id = $1 AND time >= $2::date AND time < $3::date
  AND ($4::text IS NULL OR provider = $4) AND ($5::uuid IS NULL OR account_id = $5)
"""


@dataclass(frozen=True)
class CostScope:
    org: dict[str, Any]
    start: date
    end: date
    view: str
    provider: str | None
    account_id: UUID | None

    @property
    def month(self) -> str:
        return self.start.strftime("%Y-%m")

    @property
    def column(self) -> str:
        """SQL column for the chosen view; from a fixed map, never from user input."""
        return _COLUMNS[self.view]

    @property
    def args(self) -> tuple[Any, ...]:
        return (self.org["id"], self.start, self.end, self.provider, self.account_id)

    def key(self, name: str) -> str:
        scope = f"{self.month}:{self.view}:{self.provider or 'all'}:{self.account_id or 'all'}"
        return f"dash:{self.org['id']}:{name}:{scope}"


def cost_scope(
    org: dict = Depends(get_org_access),
    month: str | None = Query(default=None),
    view: Literal["unblended", "amortized"] = Query(default="unblended"),
    provider: Provider | None = Query(default=None),
    account_id: UUID | None = Query(default=None),
) -> CostScope:
    start = parse_month(month)
    return CostScope(org, start, next_month_start(start), view, provider, account_id)


async def _compared(
    db: asyncpg.Connection, scope: CostScope, freshness: Freshness, keys: str
) -> list[asyncpg.Record]:
    return await compare(
        db,
        scope.org["id"],
        freshness,
        scope.start,
        scope.end,
        keys=keys,
        column=scope.column,
        provider=scope.provider,
        account_id=scope.account_id,
    )


async def _cache_get(key: str) -> Any:
    raw = await redis_get(key)
    return json.loads(raw) if raw else None


async def _cache_set(key: str, value: Any) -> None:
    await redis_set(key, json.dumps(value, default=str), ex=CACHE_TTL)


async def _data_as_of(db: asyncpg.Connection, scope: CostScope) -> str | None:
    value = await db.fetchval(
        """
        SELECT MAX(data_as_of) FROM cloud_accounts
        WHERE org_id = $1 AND is_active = TRUE AND ($2::uuid IS NULL OR id = $2)
        """,
        scope.org["id"],
        scope.account_id,
    )
    return value.isoformat() if value else None


def _freshness_rows(scope: CostScope, freshness: Freshness) -> list[dict[str, Any]]:
    """Up to which day each provider's costs are complete, within the viewed month."""
    last = scope.end - timedelta(days=1)
    return [
        {
            "provider": provider,
            "complete_through": min(day, last).isoformat() if day >= scope.start else None,
            "is_complete": day >= last,
            "delay": delay_of(provider).text,
        }
        for provider, day in sorted(
            freshness.by_provider(scope.provider, scope.account_id).items()
        )
    ]


@router.get("")
async def overall_costs(
    scope: CostScope = Depends(cost_scope), db: asyncpg.Connection = Depends(get_db)
) -> dict:
    cache_key = scope.key("overall")
    if cached := await _cache_get(cache_key):
        return cached
    by_provider = await db.fetch(
        f"""
        SELECT provider, SUM({scope.column}) AS total_usd,
               SUM(cost_amortized_usd) AS total_amortized_usd,
               COUNT(DISTINCT account_id) AS account_count,
               COUNT(DISTINCT service) AS service_count
        FROM cost_records WHERE {_WHERE} GROUP BY provider ORDER BY provider
        """,
        *scope.args,
    )
    freshness = await Freshness.load(db, scope.org["id"])
    compared = await _compared(db, scope, freshness, "provider")
    comparable = sum(float(r["comparable"]) for r in compared)
    previous = sum(float(r["previous"]) for r in compared)
    rows = [
        {
            "provider": r["provider"],
            "total_usd": float(r["total_usd"] or 0),
            "total_amortized_usd": float(r["total_amortized_usd"] or 0),
            "account_count": int(r["account_count"] or 0),
            "service_count": int(r["service_count"] or 0),
        }
        for r in by_provider
    ]
    payload = {
        "month": scope.month,
        "granularity": _GRANULARITY,
        "timezone": scope.org.get("timezone") or "UTC",
        "billing_day_basis": _DAY_BASIS,
        "view": scope.view,
        "data_as_of": await _data_as_of(db, scope),
        "by_provider": rows,
        "total_usd": sum(r["total_usd"] for r in rows),
        "total_amortized_usd": sum(r["total_amortized_usd"] for r in rows),
        # Both cover the same number of complete days, so they can be compared.
        "comparable_usd": comparable,
        "prev_month_total_usd": previous,
        "change_pct": change_pct(comparable, previous),
        "freshness": _freshness_rows(scope, freshness),
    }
    await _cache_set(cache_key, payload)
    return payload


@router.get("/by-service")
async def costs_by_service(
    request: Request,
    scope: CostScope = Depends(cost_scope),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    pg = get_pagination(request)
    cache_key = f"{scope.key('by-service')}:{pg['page']}:{pg['limit']}"
    if cached := await _cache_get(cache_key):
        return cached
    freshness = await Freshness.load(db, scope.org["id"])
    rows = [r for r in await _compared(db, scope, freshness, "service, provider") if r["current"]]
    total = len(rows)
    data = [
        {
            "service": r["service"],
            "provider": r["provider"],
            "total_usd": float(r["total"]),
            "comparable_usd": float(r["comparable"]),
            "prev_month_usd": float(r["previous"]),
            "change_pct": change_pct(float(r["comparable"]), float(r["previous"])),
        }
        for r in rows[pg["offset"] : pg["offset"] + pg["limit"]]
    ]
    result = paginated_response(data, total, pg["page"], pg["limit"])
    await _cache_set(cache_key, result)
    return result


@router.get("/by-account")
async def costs_by_account(
    scope: CostScope = Depends(cost_scope), db: asyncpg.Connection = Depends(get_db)
) -> list[dict]:
    """Spend per connected account, including accounts that were removed since."""
    cache_key = scope.key("by-account")
    if (cached := await _cache_get(cache_key)) is not None:
        return cached
    accounts = {
        r["id"]: r
        for r in await db.fetch(
            "SELECT id, display_name, provider, is_active FROM cloud_accounts WHERE org_id = $1",
            scope.org["id"],
        )
    }
    freshness = await Freshness.load(db, scope.org["id"])
    data = [
        {
            "account_id": str(r["account_id"]),
            "name": accounts[r["account_id"]]["display_name"],
            "provider": accounts[r["account_id"]]["provider"],
            "is_active": accounts[r["account_id"]]["is_active"],
            "total_usd": float(r["total"]),
            "change_pct": change_pct(float(r["comparable"]), float(r["previous"])),
        }
        for r in await _compared(db, scope, freshness, "account_id")
        if r["current"]
    ]
    await _cache_set(cache_key, data)
    return data


@router.get("/by-day")
async def costs_by_day(
    scope: CostScope = Depends(cost_scope), db: asyncpg.Connection = Depends(get_db)
) -> dict:
    """Day-wise spend for the month — one entry per calendar day (zeros filled).

    All providers are stored as UTC day buckets so series are comparable.
    """
    cache_key = scope.key("by-day")
    if cached := await _cache_get(cache_key):
        return cached
    rows = await db.fetch(
        f"""
        SELECT DATE(time AT TIME ZONE 'UTC') AS day, provider,
               SUM({scope.column}) AS total_usd, BOOL_OR(is_estimate) AS has_estimates
        FROM cost_records WHERE {_WHERE} GROUP BY day, provider ORDER BY day
        """,
        *scope.args,
    )
    complete = (await Freshness.load(db, scope.org["id"])).by_provider(
        scope.provider, scope.account_id
    )
    # The current month stops at today: later days have no data yet, not zero spend.
    series_end = min(scope.end, utc_now().date() + timedelta(days=1))
    by_day: dict[str, dict[str, Any]] = {
        day.isoformat(): {
            "date": day.isoformat(),
            "total_usd": 0.0,
            "by_provider": {},
            "has_estimates": False,
            "has_data": False,
            # Providers whose costs for this day are missing or can still rise.
            "pending": sorted(p for p, through in complete.items() if day > through),
        }
        for day in iter_days(scope.start, max(series_end, scope.start))
    }
    for r in rows:
        entry = by_day.get(r["day"].isoformat())
        if entry is None:
            continue
        amount = float(r["total_usd"] or 0)
        entry["total_usd"] += amount
        entry["by_provider"][r["provider"]] = amount
        entry["has_estimates"] = entry["has_estimates"] or r["has_estimates"]
        entry["has_data"] = True
    payload = {
        "month": scope.month,
        "granularity": _GRANULARITY,
        "timezone": "UTC",
        "billing_day_basis": _DAY_BASIS,
        "view": scope.view,
        "data_as_of": await _data_as_of(db, scope),
        "providers": sorted({r["provider"] for r in rows}),
        "days": list(by_day.values()),
    }
    await _cache_set(cache_key, payload)
    return payload


@router.get("/tag-keys")
async def tag_keys(
    scope: CostScope = Depends(cost_scope), db: asyncpg.Connection = Depends(get_db)
) -> list[str]:
    """Keys spend can be split by: tags from the provider and from allocation rules."""
    rows = await db.fetch(
        f"""
        SELECT key FROM (
          SELECT DISTINCT jsonb_object_keys(tags || rule_tags) AS key
          FROM cost_records WHERE {_WHERE}
          UNION
          SELECT tag_key FROM virtual_tag_rules WHERE org_id = $1 AND is_active = TRUE
        ) k ORDER BY key LIMIT 200
        """,
        *scope.args,
    )
    return [r["key"] for r in rows]


@router.get("/by-tag")
async def costs_by_tag(
    scope: CostScope = Depends(cost_scope),
    db: asyncpg.Connection = Depends(get_db),
    tag_key: str = Query(min_length=1, max_length=128),
) -> list[dict]:
    """Spend per value of one tag. `tag_value` is null for spend nobody is assigned yet."""
    key = tag_key.lower().strip()
    cache_key = f"{scope.key('by-tag')}:{key}"
    if (cached := await _cache_get(cache_key)) is not None:
        return cached
    # A rule is a deliberate decision by this workspace, so it wins over the provider's tag.
    rows = await db.fetch(
        f"""
        SELECT NULLIF((tags || rule_tags)->>$6, '') AS tag_value, SUM({scope.column}) AS total_usd
        FROM cost_records WHERE {_WHERE} GROUP BY tag_value ORDER BY total_usd DESC
        """,
        *scope.args,
        key,
    )
    grand = sum(float(r["total_usd"] or 0) for r in rows)
    data = [
        {
            "tag_value": r["tag_value"],
            "total_usd": float(r["total_usd"] or 0),
            "pct_of_total": float(r["total_usd"] or 0) / grand * 100 if grand > 0 else 0.0,
        }
        for r in rows
    ]
    await _cache_set(cache_key, data)
    return data


@router.get("/top-services")
async def top_services(
    scope: CostScope = Depends(cost_scope),
    db: asyncpg.Connection = Depends(get_db),
    limit: int = Query(default=10, ge=1, le=50),
) -> list[dict]:
    cache_key = f"{scope.key('top-services')}:{limit}"
    if (cached := await _cache_get(cache_key)) is not None:
        return cached
    rows = await db.fetch(
        f"""
        SELECT service, provider, SUM({scope.column}) AS total_usd FROM cost_records
        WHERE {_WHERE} GROUP BY service, provider ORDER BY total_usd DESC LIMIT $6
        """,
        *scope.args,
        limit,
    )
    data = [
        {
            "service": r["service"],
            "provider": r["provider"],
            "total_usd": float(r["total_usd"] or 0),
            "rank": rank,
        }
        for rank, r in enumerate(rows, start=1)
    ]
    await _cache_set(cache_key, data)
    return data


# Column names from the FinOps FOCUS specification, so other tools can read the file.
_FOCUS_COLUMNS = [
    "BillingPeriodStart",
    "BillingPeriodEnd",
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ProviderName",
    "BillingAccountId",
    "BillingAccountName",
    "ServiceName",
    "RegionId",
    "ChargeCategory",
    "BilledCost",
    "EffectiveCost",
    "BillingCurrency",
    "ConsumedQuantity",
    "ConsumedUnit",
    "Tags",
]


def _cell(value: Any) -> Any:
    """Stop spreadsheets from running a name that starts like a formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value


def _focus_csv(rows: list[asyncpg.Record], scope: CostScope) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_FOCUS_COLUMNS)
    for r in rows:
        day: date = r["day"]
        writer.writerow(
            [
                f"{scope.start}T00:00:00Z",
                f"{scope.end}T00:00:00Z",
                f"{day}T00:00:00Z",
                f"{day + timedelta(days=1)}T00:00:00Z",
                provider_label(r["provider"]),
                _cell(r["account_id"]),
                _cell(r["display_name"]),
                _cell(r["service"]),
                _cell(r["region"]),
                "Usage",
                r["cost_unblended_usd"],
                r["cost_amortized_usd"],
                "USD",
                r["usage_quantity"],
                _cell(r["usage_unit"]),
                json.dumps(r["tags"]) if not isinstance(r["tags"], str) else r["tags"],
            ]
        )
    return out.getvalue()


@router.get("/export.csv")
@limiter.limit("20/minute")
async def export_costs(
    request: Request,
    scope: CostScope = Depends(cost_scope),
    db: asyncpg.Connection = Depends(get_db),
) -> Response:
    """Every daily cost row of the month, for spreadsheets and other FinOps tools."""
    rows = await db.fetch(
        """
        SELECT (cr.time AT TIME ZONE 'UTC')::date AS day, cr.provider, ca.account_id,
               ca.display_name, cr.service, cr.region, cr.cost_unblended_usd,
               cr.cost_amortized_usd, cr.usage_quantity, cr.usage_unit,
               cr.tags || cr.rule_tags AS tags
        FROM cost_records cr JOIN cloud_accounts ca ON ca.id = cr.account_id
        WHERE cr.org_id = $1 AND cr.time >= $2::date AND cr.time < $3::date
          AND ($4::text IS NULL OR cr.provider = $4) AND ($5::uuid IS NULL OR cr.account_id = $5)
        ORDER BY cr.time, ca.display_name, cr.service
        """,
        *scope.args,
    )
    body = await asyncio.to_thread(_focus_csv, rows, scope)
    return Response(
        body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="prism-focus-{scope.month}.csv"'},
    )
