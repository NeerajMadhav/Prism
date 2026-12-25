"""Copyable least-privilege setup for each cloud provider.

What: the exact policy, CLI script or SQL an admin runs in their own cloud.
Why server-side: the AWS blocks carry PRISM's account ID and this org's external ID, and the
permission list must stay in step with the API calls the connectors make.
How to find it: `GET /v1/orgs/{org_id}/accounts/setup/{provider}`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any
from uuid import UUID

from src.config.settings import get_settings

# Every action here is used by src/services/connectors/aws.py and tried by its connection
# test; all are read-only.
_AWS_ACTIONS = [
    "ce:GetCostAndUsage",
    "ce:GetReservationUtilization",
    "ce:GetRightsizingRecommendation",
    "ce:GetSavingsPlansPurchaseRecommendation",
    "ce:GetSavingsPlansUtilizationDetails",
    "ec2:DescribeInstances",
    "ec2:DescribeRegions",
    "ec2:DescribeVolumes",
]

_AZURE_SCRIPT = """\
# Run in Azure Cloud Shell. Replace the value with your subscription ID.
SUBSCRIPTION_ID="your-subscription-id"

az ad sp create-for-rbac \\
  --name "prism-cost-reader" \\
  --role "Cost Management Reader" \\
  --scopes "/subscriptions/${SUBSCRIPTION_ID}"

# The output has: appId (client ID), password (client secret), tenant (tenant ID).
"""

_GCP_SCRIPT = """\
# Run in Google Cloud Shell. First turn on "Detailed usage cost" or "Standard usage cost"
# export under Billing > Billing export > BigQuery export.
PROJECT_ID="project-that-holds-the-export"

gcloud services enable bigquery.googleapis.com --project="$PROJECT_ID"

gcloud iam service-accounts create prism-cost-reader \\
  --display-name="PRISM Cost Reader" --project="$PROJECT_ID"

SA_EMAIL="prism-cost-reader@${PROJECT_ID}.iam.gserviceaccount.com"

# Read the billing export tables
gcloud projects add-iam-policy-binding "$PROJECT_ID" \\
  --member="serviceAccount:${SA_EMAIL}" --role="roles/bigquery.dataViewer"

# Run queries against them
gcloud projects add-iam-policy-binding "$PROJECT_ID" \\
  --member="serviceAccount:${SA_EMAIL}" --role="roles/bigquery.jobUser"

gcloud iam service-accounts keys create prism-key.json --iam-account="$SA_EMAIL"
cat prism-key.json
"""

# `{public_key}` is replaced in the browser, where the key pair is generated.
_SNOWFLAKE_SQL = """\
-- Run in a Snowflake worksheet as ACCOUNTADMIN.
USE ROLE ACCOUNTADMIN;

CREATE WAREHOUSE IF NOT EXISTS PRISM_WH
  WAREHOUSE_SIZE = XSMALL AUTO_SUSPEND = 60 AUTO_RESUME = TRUE INITIALLY_SUSPENDED = TRUE;

CREATE ROLE IF NOT EXISTS PRISM_ROLE;
GRANT USAGE ON WAREHOUSE PRISM_WH TO ROLE PRISM_ROLE;

-- Read-only usage metadata. PRISM cannot read your tables.
GRANT DATABASE ROLE SNOWFLAKE.USAGE_VIEWER TO ROLE PRISM_ROLE;
-- Billed amounts. If this line fails, skip it and enter your price per credit in PRISM.
GRANT DATABASE ROLE SNOWFLAKE.ORGANIZATION_BILLING_VIEWER TO ROLE PRISM_ROLE;

CREATE USER IF NOT EXISTS PRISM_USER
  TYPE = SERVICE DEFAULT_ROLE = PRISM_ROLE DEFAULT_WAREHOUSE = PRISM_WH;
ALTER USER PRISM_USER SET RSA_PUBLIC_KEY = '{public_key}';
GRANT ROLE PRISM_ROLE TO USER PRISM_USER;

-- Your account identifier for the form below:
SELECT CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME();
"""


# Same key pair handling as Snowflake: the public half is filled in by the browser.
_ORACLE_SCRIPT = """\
# Run in Oracle Cloud Shell as a tenancy administrator.
cat > prism_public.pem <<'PEM'
{public_key_pem}
PEM

GROUP_ID=$(oci iam group create --name PrismCostReaders \\
  --description "PRISM cost reader" --query data.id --raw-output)

# Tenancies that require an email for users: add  --email you@example.com
USER_ID=$(oci iam user create --name prism-cost-reader \\
  --description "PRISM cost reader" --query data.id --raw-output)

oci iam group add-user --group-id "$GROUP_ID" --user-id "$USER_ID"

oci iam policy create --compartment-id "$OCI_TENANCY" --name prism-cost-reader \\
  --description "PRISM reads cost data" \\
  --statements '["Allow group PrismCostReaders to read usage-report in tenancy"]'

oci iam user api-key upload --user-id "$USER_ID" --key-file prism_public.pem

# The values for the form:
echo "Tenancy OCID: $OCI_TENANCY"
echo "User OCID: $USER_ID"
oci iam region-subscription list --query 'data[?"is-home-region"]."region-name" | [0]'
"""

_DATABRICKS_SQL = """\
-- Run in the SQL editor as an account admin. Replace the ID with the application ID
-- of the service principal from step 1.
GRANT USE CATALOG ON CATALOG system TO `application-id`;
GRANT USE SCHEMA ON SCHEMA system.billing TO `application-id`;
GRANT SELECT ON TABLE system.billing.usage TO `application-id`;
GRANT SELECT ON TABLE system.billing.list_prices TO `application-id`;
"""

# Providers with one or more steps and nothing organization-specific in them.
# A step without code is something to do in the provider's own console.
_STEPS: dict[str, list[tuple[str, str, str | None]]] = {
    "azure": [
        (
            "Create a read-only service principal",
            "Needs Owner or User Access Administrator on the subscription.",
            _AZURE_SCRIPT,
        )
    ],
    "gcp": [
        (
            "Create a read-only service account",
            "Needs Owner on the project that holds the billing export.",
            _GCP_SCRIPT,
        )
    ],
    "oracle": [
        (
            "Create a read-only user",
            "Needs a tenancy administrator. Your public key is already in the script.",
            _ORACLE_SCRIPT,
        )
    ],
    "snowflake": [
        (
            "Create a read-only service user",
            "Needs the ACCOUNTADMIN role. Your public key is already in the script.",
            _SNOWFLAKE_SQL,
        )
    ],
    "databricks": [
        (
            "1. Create a service principal",
            "In the account console, open User management > Service principals and add one named "
            "prism-cost-reader. Add it to the workspace, then create an OAuth secret with the "
            "sql scope. Secrets expire, so note the date.",
            None,
        ),
        (
            "2. Let it read billing data",
            "PRISM reads usage and prices only. It cannot read your tables.",
            _DATABRICKS_SQL,
        ),
        (
            "3. Let it use a SQL warehouse",
            "Open SQL Warehouses, choose a small serverless one, and give the service principal "
            "the Can use permission.",
            None,
        ),
    ],
    "openai": [
        (
            "Create an admin key",
            "As an organization owner, open Settings > Organization > Admin keys and create one "
            "named PRISM. If you can restrict it, allow only reading usage. A normal project key "
            "cannot read costs.",
            None,
        )
    ],
    "anthropic": [
        (
            "Create an Admin API key",
            "As an organization admin in the Claude Console, open Settings > Admin keys and create "
            "one named PRISM. On Claude Enterprise, a key with only the read:analytics scope is "
            "enough. Individual accounts and the Team plan have no cost API.",
            None,
        )
    ],
}

_WARNINGS = {
    "databricks": "On Azure, Databricks charges are already in your Azure bill. If you connected "
    "that Azure subscription, do not connect Databricks too, or the spend counts twice.",
}


# The provider's own pages, so nobody has to search for where to click.
_LINKS: dict[str, list[tuple[str, str]]] = {
    "aws": [
        ("Create the policy", "https://console.aws.amazon.com/iam/home#/policies/create"),
        ("Create the role", "https://console.aws.amazon.com/iam/home#/roles/create"),
    ],
    "azure": [
        ("Open Cloud Shell", "https://shell.azure.com/bash"),
        (
            "Find your subscription ID",
            "https://portal.azure.com/#view/Microsoft_Azure_Billing/SubscriptionsBlade",
        ),
    ],
    "gcp": [
        ("Turn on billing export", "https://console.cloud.google.com/billing/export"),
        ("Open Cloud Shell", "https://shell.cloud.google.com/?show=terminal"),
    ],
    "oracle": [("Open Cloud Shell", "https://cloud.oracle.com/?cloudshell=true")],
    "snowflake": [("Open Snowflake", "https://app.snowflake.com")],
    "databricks": [
        ("Account console (AWS)", "https://accounts.cloud.databricks.com"),
        ("Account console (Azure)", "https://accounts.azuredatabricks.net"),
        ("Account console (Google Cloud)", "https://accounts.gcp.databricks.com"),
    ],
    "openai": [
        ("Create the admin key", "https://platform.openai.com/settings/organization/admin-keys"),
        ("Find your organization ID", "https://platform.openai.com/settings/organization/general"),
    ],
    "anthropic": [
        ("Create the admin key", "https://platform.claude.com/settings/admin-keys"),
        ("Find your organization ID", "https://platform.claude.com/settings/organization"),
    ],
}


def org_external_id(org_id: UUID) -> str:
    """Stable, unguessable AWS external ID per org (protects against confused deputy)."""
    key = get_settings().encryption_key.encode()
    digest = hmac.new(key, f"aws-external-id:{org_id}".encode(), hashlib.sha256).hexdigest()
    return f"prism-{digest[:32]}"


def setup_blocks(provider: str, org_id: UUID) -> dict[str, Any]:
    """Setup data for one provider: links, ordered copyable blocks, any problem to show."""
    links = [{"label": label, "url": url} for label, url in _LINKS[provider]]
    if provider == "aws":
        account = get_settings().prism_aws_account_id.strip()
        if account == "123456789012":  # the placeholder shipped in .env.example
            account = ""
        external_id = org_external_id(org_id)
        policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Sid": "PrismReadOnly",
                    "Effect": "Allow",
                    "Action": _AWS_ACTIONS,
                    "Resource": "*",
                }
            ],
        }
        trust = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": f"arn:aws:iam::{account or 'PRISM_ACCOUNT_ID'}:root"},
                    "Action": "sts:AssumeRole",
                    "Condition": {"StringEquals": {"sts:ExternalId": external_id}},
                }
            ],
        }
        return {
            "provider": provider,
            "external_id": external_id,
            "links": links,
            "warning": None
            if account
            else "The server has no PRISM_AWS_ACCOUNT_ID set. Set it, or replace "
            "PRISM_ACCOUNT_ID in the trust policy with the AWS account PRISM runs as.",
            "blocks": [
                {
                    "title": "1. Permission policy",
                    "help": "IAM > Policies > Create policy > JSON. Name it PrismReadOnly.",
                    "code": json.dumps(policy, indent=2),
                },
                {
                    "title": "2. Trust policy",
                    "help": "IAM > Roles > Create role > Custom trust policy. "
                    "Attach PrismReadOnly, then copy the role ARN.",
                    "code": json.dumps(trust, indent=2),
                },
            ],
        }
    return {
        "provider": provider,
        "external_id": None,
        "links": links,
        "warning": _WARNINGS.get(provider),
        "blocks": [
            {"title": title, "help": help_text, "code": code}
            for title, help_text, code in _STEPS[provider]
        ],
    }
