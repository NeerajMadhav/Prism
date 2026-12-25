"""Oracle Cloud (OCI) spend from the Usage API.

What: daily cost of a whole tenancy by service and region.
Why signed by hand: one POST does not justify Oracle's large SDK, and the signature is a plain
RSA-SHA256 over a few headers. Reference:
https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, date, datetime
from email.utils import format_datetime
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey

from src.services.connectors.base import Connector, cost_row, windows
from src.services.connectors.keys import load_private_key
from src.types.models import ConnectorResult
from src.utils.retry import with_retry

_PATH = "/20200107/usage"
_WINDOW_DAYS = 31  # keeps each response small; the API pages beyond that


def key_fingerprint(key: RSAPrivateKey) -> str:
    """The ID Oracle shows for an API key: MD5 of the public key, as colon-separated hex."""
    public = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    digest = hashlib.md5(public, usedforsecurity=False).hexdigest()
    return ":".join(digest[i : i + 2] for i in range(0, 32, 2))


class OracleConnector(Connector):
    def __init__(self, credentials: dict[str, Any], account_id: str) -> None:
        self.account_id = account_id
        self.tenancy = credentials["tenancy_ocid"]
        self._key = load_private_key(credentials["private_key"])
        self._key_id = f"{self.tenancy}/{credentials['user_ocid']}/{key_fingerprint(self._key)}"
        self._host = f"usageapi.{credentials['home_region']}.oci.oraclecloud.com"

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        rows: list[ConnectorResult] = []
        for start, end in windows(start_date, end_date, _WINDOW_DAYS):
            rows += await with_retry(lambda s=start, e=end: self._window(s, e))  # type: ignore[misc]
        return rows

    async def _window(self, start: date, end: date) -> list[ConnectorResult]:
        body = json.dumps(
            {
                "tenantId": self.tenancy,
                "timeUsageStarted": f"{start.isoformat()}T00:00:00Z",
                "timeUsageEnded": f"{end.isoformat()}T00:00:00Z",
                "granularity": "DAILY",
                "queryType": "COST",
                "groupBy": ["service", "region"],
            }
        ).encode()
        rows: list[ConnectorResult] = []
        page = ""
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=False) as client:
            while True:
                url = httpx.URL(
                    f"https://{self._host}{_PATH}", params={"page": page} if page else None
                )
                target = url.raw_path.decode()
                resp = await client.post(url, content=body, headers=self._sign(target, body))
                resp.raise_for_status()
                rows += [row for item in resp.json().get("items") or [] if (row := _row(item))]
                page = resp.headers.get("opc-next-page", "")
                if not page:
                    return rows

    def _sign(self, target: str, body: bytes) -> dict[str, str]:
        headers = {
            "date": format_datetime(datetime.now(tz=UTC), usegmt=True),
            "host": self._host,
            "content-length": str(len(body)),
            "content-type": "application/json",
            "x-content-sha256": base64.b64encode(hashlib.sha256(body).digest()).decode(),
        }
        signed = ["(request-target)", *headers]
        text = "\n".join([f"(request-target): post {target}", *(f"{k}: {v}" for k, v in headers.items())])
        signature = base64.b64encode(
            self._key.sign(text.encode(), padding.PKCS1v15(), hashes.SHA256())
        ).decode()
        headers["authorization"] = (
            f'Signature version="1",keyId="{self._key_id}",algorithm="rsa-sha256",'
            f'headers="{" ".join(signed)}",signature="{signature}"'
        )
        return headers


def _row(item: dict[str, Any]) -> ConnectorResult | None:
    amount = float(item.get("computedAmount") or 0)
    if amount == 0 or item.get("isForecast"):
        return None
    return cost_row(
        date.fromisoformat(item["timeUsageStarted"][:10]),
        f"Oracle {str(item.get('service') or 'other').replace('_', ' ').title()}",
        amount,
        region=str(item.get("region") or ""),
        currency=str(item.get("currency") or "USD").strip() or "USD",
    )
