"""AWS cost and resource connector via boto3."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

from src.config.settings import get_settings
from src.services.connectors.base import Probe, run_probes
from src.services.connectors.tags import normalize_tags
from src.types.models import ConnectorResult, HealthCheckResult
from src.utils.logger import get_logger

logger = get_logger(__name__)

# us-east-1 list prices: good enough to rank unattached volumes, labelled as estimates.
_EBS_USD_PER_GB_MONTH = {
    "gp3": 0.08,
    "gp2": 0.10,
    "io1": 0.125,
    "io2": 0.125,
    "st1": 0.045,
    "sc1": 0.015,
    "standard": 0.05,
}


def _iso_day(value: Any) -> date | None:
    """Calendar day from an AWS ISO timestamp; None when missing or malformed."""
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _parse_rightsizing(rec: dict[str, Any]) -> dict[str, Any] | None:
    """Turn one Cost Explorer rightsizing entry into a PRISM recommendation."""
    current = rec.get("CurrentInstance", {})
    resource_id = current.get("ResourceId")
    if not resource_id:
        return None
    details = current.get("ResourceDetails", {}).get("EC2ResourceDetails", {})
    name = current.get("InstanceName") or resource_id
    now_type = details.get("InstanceType", "its current size")
    base = {"resource_id": resource_id, "confidence": "high"}
    if rec.get("RightsizingType") == "Terminate":
        savings = rec.get("TerminateRecommendationDetail", {}).get("EstimatedMonthlySavings")
        return {
            **base,
            "key": f"terminate:{resource_id}",
            "type": "idle_resource",
            "title": f"Stop idle EC2 instance {name}",
            "description": (
                f"AWS reports {name} ({now_type}) as idle over the last 14 days. "
                "Confirm nothing depends on it, then stop or terminate it."
            ),
            "savings": float(savings or 0),
        }
    targets = rec.get("ModifyRecommendationDetail", {}).get("TargetInstances", [])
    if not targets:
        return None
    best = max(targets, key=lambda t: float(t.get("EstimatedMonthlySavings") or 0))
    new_type = (
        best.get("ResourceDetails", {}).get("EC2ResourceDetails", {}).get("InstanceType")
        or "a smaller size"
    )
    return {
        **base,
        "key": f"rightsize:{resource_id}",
        "type": "rightsizing",
        "title": f"Resize EC2 instance {name} to {new_type}",
        "description": (
            f"{name} runs on {now_type} but its recent usage fits {new_type}. "
            "Resizing needs a short stop and start."
        ),
        "savings": float(best.get("EstimatedMonthlySavings") or 0),
    }


def _permission_probes(ce: Any, ec2: Any) -> list[Probe]:
    """One call per action in the permission policy, each as small as AWS allows."""
    today = datetime.now(tz=UTC).date()
    day = {"Start": (today - timedelta(days=1)).isoformat(), "End": today.isoformat()}
    month = {"Start": (today - timedelta(days=30)).isoformat(), "End": today.isoformat()}

    def probe(action: str, purpose: str, call: Callable[[], Any]) -> Probe:
        def attempt() -> None:
            try:
                call()
            except ClientError as exc:
                error = exc.response.get("Error", {})
                # Cost Explorer also says "access denied" for features that are switched off.
                # Only this wording means that the policy lacks the action.
                if error.get("Code") == "UnauthorizedOperation" or (
                    "not authorized to perform" in error.get("Message", "")
                ):
                    raise RuntimeError("Not allowed by the role's permission policy.") from exc
                if action == "ce:GetCostAndUsage":
                    raise  # without costs there is nothing to sync, whatever the reason
                logger.info("aws_probe_no_data", action=action, code=error.get("Code"))

        return Probe(action, purpose, lambda: asyncio.to_thread(attempt))

    return [
        probe(
            "ce:GetCostAndUsage",
            "Daily costs",
            lambda: ce.get_cost_and_usage(
                TimePeriod=day, Granularity="DAILY", Metrics=["NetUnblendedCost"]
            ),
        ),
        probe(
            "ce:GetReservationUtilization",
            "Use of Reserved Instances",
            lambda: ce.get_reservation_utilization(TimePeriod=month),
        ),
        probe(
            "ce:GetRightsizingRecommendation",
            "Advice on oversized servers",
            lambda: ce.get_rightsizing_recommendation(Service="AmazonEC2", PageSize=1),
        ),
        probe(
            "ce:GetSavingsPlansPurchaseRecommendation",
            "Advice on Savings Plans",
            lambda: ce.get_savings_plans_purchase_recommendation(
                SavingsPlansType="COMPUTE_SP",
                TermInYears="ONE_YEAR",
                PaymentOption="NO_UPFRONT",
                LookbackPeriodInDays="THIRTY_DAYS",
            ),
        ),
        probe(
            "ce:GetSavingsPlansUtilizationDetails",
            "Use of Savings Plans",
            lambda: ce.get_savings_plans_utilization_details(TimePeriod=month),
        ),
        # DryRun answers "would be allowed" or "not allowed" without listing anything.
        probe(
            "ec2:DescribeInstances", "List servers", lambda: ec2.describe_instances(DryRun=True)
        ),
        probe("ec2:DescribeRegions", "List regions", lambda: ec2.describe_regions(DryRun=True)),
        probe(
            "ec2:DescribeVolumes",
            "Find unattached disks",
            lambda: ec2.describe_volumes(DryRun=True),
        ),
    ]


class AWSConnector:
    """STS assume-role then Cost Explorer + EC2 discovery."""

    def __init__(self, credentials: dict[str, Any], account_id: str) -> None:
        self.role_arn = credentials["role_arn"]
        self.external_id = credentials["external_id"]
        self.region = credentials.get("region", "us-east-1")
        self.account_id = account_id
        # A management account reports its whole organization. Turned off, member accounts can
        # be connected separately without counting their spend twice.
        self.include_members = bool(credentials.get("include_member_accounts", True))
        self._session: dict[str, str] | None = None

    def _assume_role(self) -> dict[str, str]:
        if self._session:
            return self._session
        settings = get_settings()
        # PRISM's own identity: keys from settings, else boto3's default chain (instance role).
        own_keys: dict[str, str] = {}
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            own_keys = {
                "aws_access_key_id": settings.aws_access_key_id,
                "aws_secret_access_key": settings.aws_secret_access_key,
            }
        sts = boto3.client("sts", region_name=self.region, **own_keys)
        resp = sts.assume_role(
            RoleArn=self.role_arn,
            RoleSessionName="prism",
            ExternalId=self.external_id,
        )
        creds = resp["Credentials"]
        self._session = {
            "aws_access_key_id": creds["AccessKeyId"],
            "aws_secret_access_key": creds["SecretAccessKey"],
            "aws_session_token": creds["SessionToken"],
        }
        return self._session

    def _client(self, service: str, region: str | None = None) -> Any:
        session_creds = self._assume_role()
        return boto3.client(
            service,
            region_name=region or self.region,
            **session_creds,
        )

    async def health_check(self) -> HealthCheckResult:
        """Use the role, then try each action of the policy in permissions.py."""
        try:
            # Clients are made one after the other: creating them in parallel is not thread-safe.
            ce, ec2 = await asyncio.to_thread(
                lambda: (self._client("ce", "us-east-1"), self._client("ec2"))
            )
        except NoCredentialsError:
            return HealthCheckResult(
                ok=False,
                error="The PRISM server has no AWS identity of its own yet. Whoever runs it must "
                "set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY, or give it an instance role.",
            )
        except Exception as exc:
            logger.warning("aws_assume_role_failed", account_id=self.account_id, error=str(exc))
            return HealthCheckResult(
                ok=False,
                error="PRISM cannot use this role. Check the role ARN, the trust policy and the "
                f"external ID. AWS said: {exc}",
            )
        return await run_probes(self.account_id, _permission_probes(ce, ec2))

    def _cost_filter(self) -> dict[str, Any]:
        charges = {
            "Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}
        }
        if self.include_members:
            return charges
        only_this = {"Dimensions": {"Key": "LINKED_ACCOUNT", "Values": [self.account_id]}}
        return {"And": [charges, only_this]}

    async def get_cost_and_usage(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        return await asyncio.to_thread(self._get_cost_and_usage_sync, start_date, end_date)

    def _get_cost_and_usage_sync(self, start_date: date, end_date: date) -> list[ConnectorResult]:
        ce = self._client("ce", "us-east-1")
        results: list[ConnectorResult] = []
        token: str | None = None
        while True:
            # Net* metrics include discounts; exclude Credit/Refund RECORD_TYPE
            # (AWS CE / FinOps best practice for operational spend views).
            params: dict[str, Any] = {
                "TimePeriod": {"Start": start_date.isoformat(), "End": end_date.isoformat()},
                "Granularity": "DAILY",
                "Metrics": ["NetUnblendedCost", "NetAmortizedCost", "UsageQuantity"],
                "GroupBy": [
                    {"Type": "DIMENSION", "Key": "SERVICE"},
                    {"Type": "DIMENSION", "Key": "REGION"},
                ],
                "Filter": self._cost_filter(),
            }
            if token:
                params["NextPageToken"] = token
            resp = ce.get_cost_and_usage(**params)
            for row in resp.get("ResultsByTime", []):
                # AWS CE DAILY Start is the calendar day; Estimated marks incomplete days.
                day = datetime.fromisoformat(row["TimePeriod"]["Start"]).replace(
                    hour=0, minute=0, second=0, microsecond=0, tzinfo=UTC
                )
                is_estimate = bool(row.get("Estimated", False))
                for group in row.get("Groups", []):
                    keys = group.get("Keys", ["", ""])
                    service = keys[0] if keys else "Unknown"
                    region = keys[1] if len(keys) > 1 else ""
                    metrics = group.get("Metrics", {})
                    unblended = float(metrics.get("NetUnblendedCost", {}).get("Amount", 0) or 0)
                    amortized = float(metrics.get("NetAmortizedCost", {}).get("Amount", 0) or 0)
                    if unblended == 0 and amortized == 0:
                        continue
                    usage_qty_raw = metrics.get("UsageQuantity", {}).get("Amount")
                    usage_qty = float(usage_qty_raw) if usage_qty_raw else None
                    usage_unit = metrics.get("UsageQuantity", {}).get("Unit")
                    currency = str(metrics.get("NetUnblendedCost", {}).get("Unit") or "USD")
                    results.append(
                        ConnectorResult(
                            time=day,
                            service=service,
                            region=region,
                            cost_usd=unblended,
                            cost_unblended_usd=unblended,
                            cost_amortized_usd=amortized,
                            usage_quantity=usage_qty,
                            usage_unit=usage_unit,
                            tags={},
                            is_estimate=is_estimate,
                            currency=currency,
                        )
                    )
            token = resp.get("NextPageToken")
            if not token:
                break
        return results

    async def get_resources(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._get_resources_sync)

    def _get_resources_sync(self) -> list[dict[str, Any]]:
        """EC2 instances and EBS volumes in every enabled region."""
        ec2 = self._client("ec2", self.region)
        regions = [r["RegionName"] for r in ec2.describe_regions().get("Regions", [])]
        resources: list[dict[str, Any]] = []
        for region in regions or [self.region]:
            try:
                resources.extend(self._region_resources(region))
            except Exception as exc:
                # One region blocked by an SCP must not hide the others.
                logger.warning("aws_region_inventory_failed", region=region, error=str(exc))
        return resources

    def _region_resources(self, region: str) -> list[dict[str, Any]]:
        ec2 = self._client("ec2", region)
        resources: list[dict[str, Any]] = []
        for page in ec2.get_paginator("describe_instances").paginate():
            for reservation in page.get("Reservations", []):
                for inst in reservation.get("Instances", []):
                    instance_id = inst.get("InstanceId", "")
                    tags = normalize_tags(inst.get("Tags") or [])
                    resources.append(
                        {
                            "resource_id": instance_id,
                            "resource_type": "ec2:instance",
                            "name": tags.get("name", instance_id),
                            "region": region,
                            "tags": tags,
                            "metadata": {
                                "state": inst.get("State", {}).get("Name"),
                                "instance_type": inst.get("InstanceType"),
                            },
                        }
                    )
        for page in ec2.get_paginator("describe_volumes").paginate():
            for vol in page.get("Volumes", []):
                volume_id = vol.get("VolumeId", "")
                tags = normalize_tags(vol.get("Tags") or [])
                size_gb = float(vol.get("Size") or 0)
                resources.append(
                    {
                        "resource_id": volume_id,
                        "resource_type": "ebs:volume",
                        "name": tags.get("name", volume_id),
                        "region": region,
                        "tags": tags,
                        # "available" means attached to nothing but still billed.
                        "is_idle": vol.get("State") == "available",
                        "last_cost_usd": size_gb
                        * _EBS_USD_PER_GB_MONTH.get(vol.get("VolumeType", ""), 0.08),
                        "metadata": {
                            "size_gb": size_gb,
                            "volume_type": vol.get("VolumeType"),
                            "state": vol.get("State"),
                        },
                    }
                )
        return resources

    async def get_recommendations(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._get_recommendations_sync)

    def _get_recommendations_sync(self) -> list[dict[str, Any]]:
        """AWS's own EC2 rightsizing and Savings Plans advice (Cost Explorer)."""
        ce = self._client("ce", "us-east-1")
        out: list[dict[str, Any]] = []
        token: str | None = None
        while True:
            params: dict[str, Any] = {"Service": "AmazonEC2"}
            if token:
                params["NextPageToken"] = token
            resp = ce.get_rightsizing_recommendation(**params)
            for rec in resp.get("RightsizingRecommendations", []):
                parsed = _parse_rightsizing(rec)
                if parsed:
                    out.append(parsed)
            token = resp.get("NextPageToken")
            if not token:
                break
        plan = ce.get_savings_plans_purchase_recommendation(
            SavingsPlansType="COMPUTE_SP",
            TermInYears="ONE_YEAR",
            PaymentOption="NO_UPFRONT",
            LookbackPeriodInDays="THIRTY_DAYS",
        )
        summary = plan.get("SavingsPlansPurchaseRecommendation", {}).get(
            "SavingsPlansPurchaseRecommendationSummary", {}
        )
        savings = float(summary.get("EstimatedMonthlySavingsAmount") or 0)
        hourly = float(summary.get("HourlyCommitmentToPurchase") or 0)
        if savings > 0 and hourly > 0:
            out.append(
                {
                    "key": "savings_plan:compute:1y",
                    "type": "commitment",
                    "title": f"Buy a Compute Savings Plan (${hourly:,.3f}/hour)",
                    "description": (
                        "AWS recommends a 1-year, no-upfront Compute Savings Plan based on your "
                        "last 30 days of usage. Check that this usage will continue before buying: "
                        "the commitment cannot be cancelled."
                    ),
                    "savings": savings,
                    "confidence": "high",
                }
            )
        return out

    async def get_commitments(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._get_commitments_sync)

    def _get_commitments_sync(self) -> list[dict[str, Any]]:
        ce = self._client("ce", "us-east-1")
        today = datetime.now(tz=UTC).date()
        period = {"Start": (today - timedelta(days=30)).isoformat(), "End": today.isoformat()}
        commitments: list[dict[str, Any]] = []
        try:
            util = ce.get_reservation_utilization(
                TimePeriod=period, GroupBy=[{"Type": "DIMENSION", "Key": "SUBSCRIPTION_ID"}]
            )
            for window in util.get("UtilizationsByTime", []):
                for group in window.get("Groups", []):
                    attrs = group.get("Attributes", {})
                    usage = group.get("Utilization", {})
                    commitments.append(
                        {
                            "commitment_type": "reserved_instance",
                            "resource_type": attrs.get("instanceType"),
                            "arn_or_id": attrs.get("subscriptionId") or group.get("Value", ""),
                            "start_date": _iso_day(attrs.get("startDateTime")),
                            "end_date": _iso_day(attrs.get("endDateTime")),
                            "monthly_cost": float(usage.get("TotalAmortizedFee") or 0),
                            "utilization_pct": float(usage.get("UtilizationPercentage") or 0),
                        }
                    )
        except ce.exceptions.DataUnavailableException:
            logger.info("aws_no_reservations", account_id=self.account_id)
        try:
            plans = ce.get_savings_plans_utilization_details(TimePeriod=period)
            for plan in plans.get("SavingsPlansUtilizationDetails", []):
                attrs = plan.get("Attributes", {})
                commitments.append(
                    {
                        "commitment_type": "savings_plan",
                        "resource_type": attrs.get("SavingsPlansType"),
                        "arn_or_id": plan.get("SavingsPlanArn", ""),
                        "start_date": _iso_day(attrs.get("StartDateTime")),
                        "end_date": _iso_day(attrs.get("EndDateTime")),
                        "monthly_cost": float(
                            plan.get("AmortizedCommitment", {}).get("TotalAmortizedCommitment") or 0
                        ),
                        "utilization_pct": float(
                            plan.get("Utilization", {}).get("UtilizationPercentage") or 0
                        ),
                    }
                )
        except ce.exceptions.DataUnavailableException:
            logger.info("aws_no_savings_plans", account_id=self.account_id)
        return commitments
