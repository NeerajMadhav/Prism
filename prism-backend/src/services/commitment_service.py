"""Commitment sync and expiry tracking."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import UUID

from src.services.connectors.registry import get_connector
from src.utils.date_utils import utc_now
from src.utils.encrypt import aes_decrypt
from src.utils.logger import get_logger

logger = get_logger(__name__)


class CommitmentService:
    """Sync commitment utilization from cloud connectors."""

    @staticmethod
    async def sync_for_org(conn: Any, org_id: UUID) -> int:
        accounts = await conn.fetch(
            """
            SELECT ca.id, ca.provider, ca.credentials_enc, ca.account_id, o.currency
            FROM cloud_accounts ca JOIN organizations o ON o.id = ca.org_id
            WHERE ca.org_id = $1 AND ca.is_active = TRUE
            """,
            org_id,
        )
        upserted = 0
        for account in accounts:
            try:
                creds_plain = aes_decrypt(account["credentials_enc"])
                connector = get_connector(
                    account["provider"],
                    creds_plain,
                    account["account_id"],
                    default_currency=account["currency"],
                )
                commitments = await connector.get_commitments()
            except Exception as exc:
                logger.warning(
                    "commitment_sync_skipped",
                    org_id=str(org_id),
                    account_id=str(account["id"]),
                    error=str(exc),
                )
                continue
            # Replace the account's rows: the provider list is complete, and commitments have
            # no unique key here, so inserting again would duplicate them every day.
            await conn.execute("DELETE FROM commitment_records WHERE account_id = $1", account["id"])
            for item in commitments:
                status = item.get("status", "active")
                end_date = item.get("end_date")
                if isinstance(end_date, str):
                    end_date = date.fromisoformat(end_date)
                today = utc_now().date()
                if end_date and end_date <= today + timedelta(days=30):
                    status = "expiring_soon"
                if end_date and end_date < today:
                    status = "expired"
                await conn.execute(
                    """
                    INSERT INTO commitment_records (
                      org_id, account_id, provider, commitment_type, resource_type,
                      arn_or_id, start_date, end_date, monthly_cost,
                      utilization_pct, coverage_pct, status, last_synced
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,NOW())
                    """,
                    org_id,
                    account["id"],
                    account["provider"],
                    item.get("commitment_type", "unknown"),
                    item.get("resource_type"),
                    item.get("arn_or_id"),
                    item.get("start_date"),
                    end_date,
                    item.get("monthly_cost"),
                    item.get("utilization_pct"),
                    item.get("coverage_pct"),
                    status,
                )
                upserted += 1
        return upserted
