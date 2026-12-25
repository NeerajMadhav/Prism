"""GCP billing export connector via BigQuery.

Aligned with Google docs / FinOps practice:
- Aggregate by DATE(usage_start_time), not export_time
- Net cost = SUM(cost) + SUM(credits.amount)
- Filter on usage_start_time / DATE to limit scan cost
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any

from google.api_core.exceptions import Forbidden
from google.cloud import bigquery
from google.oauth2 import service_account

from src.services.connectors.base import Probe, run_probes
from src.types.models import ConnectorResult, HealthCheckResult
from src.utils.date_utils import to_utc_day


class GCPConnector:
    """Read cost from BigQuery billing export tables (one row per calendar day)."""

    def __init__(self, credentials: dict[str, Any], account_id: str) -> None:
        self.project_id = credentials["project_id"]
        self.dataset_id = credentials["dataset_id"]
        self.table_prefix = credentials["table_prefix"]
        self.service_account_info = credentials["service_account_json"]
        self.account_id = account_id
        creds = service_account.Credentials.from_service_account_info(self.service_account_info)
        self._client = bigquery.Client(project=self.project_id, credentials=creds)

    async def health_check(self) -> HealthCheckResult:
        return await run_probes(
            self.account_id,
            [
                Probe(
                    "BigQuery Job User",
                    "Run the cost query",
                    lambda: asyncio.to_thread(self._try_job),
                ),
                Probe(
                    "BigQuery Data Viewer",
                    "Read the billing export",
                    lambda: asyncio.to_thread(self._try_export),
                ),
            ],
        )

    def _try_job(self) -> None:
        # Dry runs are free and need the same permission as a real query.
        self._client.query("SELECT 1", job_config=bigquery.QueryJobConfig(dry_run=True))

    def _try_export(self) -> None:
        tables = self._client.list_tables(f"{self.project_id}.{self.dataset_id}")
        if not any(table.table_id.startswith(self.table_prefix) for table in tables):
            raise RuntimeError(
                f"No table in {self.dataset_id} starts with {self.table_prefix}. "
                "Google creates it within a day after the billing export is turned on."
            )
        today = datetime.now(tz=UTC).date()
        try:
            self._run_query(today - timedelta(days=1), today, dry_run=True)
        except Forbidden as exc:
            # The other check already reports this one.
            if "bigquery.jobs.create" not in str(exc):
                raise

    def _run_query(self, start_date: date, end_date: date, *, dry_run: bool = False) -> Any:
        table_ref = f"`{self.project_id}.{self.dataset_id}.{self.table_prefix}*`"
        # Net cost includes credits (promos, CUDs, sustained use) — matches Cloud Billing UI.
        query = f"""
            SELECT
                DATE(usage_start_time) AS usage_day,
                service.description AS service,
                IFNULL(location.region, '') AS region,
                currency,
                SUM(cost) + SUM(IFNULL((SELECT SUM(c.amount) FROM UNNEST(credits) c), 0)) AS net_cost
            FROM {table_ref}
            WHERE DATE(usage_start_time) >= @start_date
              AND DATE(usage_start_time) < @end_date
            GROUP BY usage_day, service, region, currency
            HAVING net_cost != 0
        """
        job_config = bigquery.QueryJobConfig(
            dry_run=dry_run,
            use_query_cache=False,
            query_parameters=[
                bigquery.ScalarQueryParameter("start_date", "DATE", start_date),
                bigquery.ScalarQueryParameter("end_date", "DATE", end_date),
            ],
        )
        job = self._client.query(query, job_config=job_config)
        return None if dry_run else list(job.result())

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        rows = await asyncio.to_thread(self._run_query, start_date, end_date)
        results: list[ConnectorResult] = []
        for row in rows:
            cost_local = float(row.net_cost or 0)
            if cost_local == 0:
                continue
            currency = str(getattr(row, "currency", None) or "USD").upper()
            usage_day = row.usage_day
            if isinstance(usage_day, datetime):
                usage_day = usage_day.date()
            results.append(
                ConnectorResult(
                    time=to_utc_day(usage_day),
                    service=str(row.service or "Unknown"),
                    region=str(row.region or ""),
                    cost_usd=cost_local,
                    cost_unblended_usd=cost_local,
                    cost_amortized_usd=cost_local,
                    tags={},
                    currency=currency,
                )
            )
        return results

    async def get_resources(self) -> list[dict[str, Any]]:
        return []

    async def get_recommendations(self) -> list[dict[str, Any]]:
        # GCP's Recommender API needs per-project, per-zone access beyond the billing
        # export; the spend-based rules in RecommendationService cover GCP instead.
        return []

    async def get_commitments(self) -> list[dict[str, Any]]:
        return []
