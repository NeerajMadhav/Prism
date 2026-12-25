/**
 * PRISM FinOps — connection form fields per provider, and how they become API credentials.
 *
 * One definition serves both adding a connection and replacing its credentials. The
 * server validates the format; this only checks that required values are present and parse.
 */

import type { Credentials, Provider } from '@/types/accounts';

export interface CredentialField {
  name: string;
  label: string;
  help?: string;
  placeholder?: string;
  secret?: boolean;
  multiline?: boolean;
  optional?: boolean;
  defaultValue?: string;
  /** A yes/no choice; the text is 'true' or 'false'. */
  boolean?: boolean;
  number?: { min: number; max?: number; message: string };
}

export type CredentialValues = Record<string, string>;

export const CREDENTIAL_FIELDS: Record<Provider, CredentialField[]> = {
  aws: [
    {
      name: 'role_arn',
      label: 'Role ARN',
      help: 'On the summary page of the role you created.',
      placeholder: 'arn:aws:iam::111122223333:role/PrismReadOnly',
    },
    {
      name: 'external_id',
      label: 'External ID',
      help: 'Must match the trust policy. Filled in for you.',
    },
    { name: 'region', label: 'Main region', defaultValue: 'us-east-1' },
    {
      name: 'include_member_accounts',
      label: 'Include member accounts',
      help: 'For a management account. Turn it off if you connect the member accounts one by one, or their spend counts twice.',
      boolean: true,
      defaultValue: 'true',
    },
  ],
  azure: [
    { name: 'tenant_id', label: 'Tenant ID', help: '“tenant” in the script output.' },
    { name: 'client_id', label: 'Client ID', help: '“appId” in the script output.' },
    {
      name: 'client_secret',
      label: 'Client secret',
      help: '“password” in the script output.',
      secret: true,
    },
    { name: 'subscription_id', label: 'Subscription ID' },
  ],
  gcp: [
    {
      name: 'service_account_json',
      label: 'Service account key (JSON)',
      help: 'The whole content of prism-key.json.',
      placeholder: '{ "type": "service_account", … }',
      multiline: true,
    },
    {
      name: 'project_id',
      label: 'Project ID',
      help: 'The project that holds the billing export. Filled in from the key.',
    },
    { name: 'dataset_id', label: 'Billing export dataset', placeholder: 'billing_export' },
    {
      name: 'table_prefix',
      label: 'Table name starts with',
      help: 'Change it only if you renamed the export table.',
      defaultValue: 'gcp_billing_export_v1_',
    },
  ],
  snowflake: [
    {
      name: 'account_identifier',
      label: 'Account identifier',
      help: 'The last line of the script prints it.',
      placeholder: 'MYORG-MYACCOUNT',
    },
    { name: 'username', label: 'User', defaultValue: 'PRISM_USER' },
    {
      name: 'private_key',
      label: 'Private key',
      help: 'Filled in when you generate the key pair above.',
      placeholder: '-----BEGIN PRIVATE KEY-----',
      multiline: true,
    },
    {
      name: 'private_key_passphrase',
      label: 'Key passphrase',
      help: 'Only if your own key has one.',
      secret: true,
      optional: true,
    },
    { name: 'role', label: 'Role', defaultValue: 'PRISM_ROLE' },
    { name: 'warehouse', label: 'Warehouse', defaultValue: 'PRISM_WH' },
    {
      name: 'credit_price_usd',
      label: 'Price per credit (USD)',
      help: 'Used only when PRISM cannot read your billed amounts.',
      placeholder: '3.00',
      optional: true,
      number: { min: 0.01, message: 'Enter a price above 0' },
    },
  ],
  oracle: [
    {
      name: 'tenancy_ocid',
      label: 'Tenancy OCID',
      help: 'The end of the script prints this, the user and the region.',
      placeholder: 'ocid1.tenancy.oc1..',
    },
    { name: 'user_ocid', label: 'User OCID', placeholder: 'ocid1.user.oc1..' },
    { name: 'home_region', label: 'Home region', placeholder: 'us-ashburn-1' },
    {
      name: 'private_key',
      label: 'Private key',
      help: 'Filled in when you generate the key pair above.',
      placeholder: '-----BEGIN PRIVATE KEY-----',
      multiline: true,
    },
  ],
  databricks: [
    {
      name: 'account_id',
      label: 'Account ID',
      help: 'In the account console, open the menu at the top right.',
    },
    {
      name: 'workspace_host',
      label: 'Workspace address',
      help: 'Copy it from your browser’s address bar.',
      placeholder: 'dbc-a1b2c3d4-e5f6.cloud.databricks.com',
    },
    {
      name: 'warehouse_id',
      label: 'SQL warehouse ID',
      help: 'On the warehouse’s overview page, next to its name.',
    },
    { name: 'client_id', label: 'Application ID of the service principal' },
    { name: 'client_secret', label: 'OAuth secret', secret: true },
    {
      name: 'discount_percent',
      label: 'Your discount (%)',
      help: 'Databricks only shares list prices. Enter your contract discount to match your bill.',
      placeholder: '0',
      optional: true,
      number: { min: 0, max: 99, message: 'Enter a number from 0 to 99' },
    },
  ],
  openai: [
    {
      name: 'organization_id',
      label: 'Organization ID',
      help: 'Settings > Organization > General.',
      placeholder: 'org-…',
    },
    { name: 'admin_key', label: 'Admin key', placeholder: 'sk-admin-…', secret: true },
  ],
  anthropic: [
    {
      name: 'organization_id',
      label: 'Organization ID',
      help: 'Settings > Organization in the Claude Console.',
    },
    { name: 'admin_key', label: 'Admin API key', placeholder: 'sk-ant-admin…', secret: true },
  ],
};

export function defaultValues(provider: Provider): CredentialValues {
  return Object.fromEntries(
    CREDENTIAL_FIELDS[provider].map((field) => [field.name, field.defaultValue ?? '']),
  );
}

function parseKeyFile(text: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(text);
    return typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

/** Applies one edit; pasting a Google key also fills in an empty project ID. */
export function applyEdit(
  values: CredentialValues,
  name: string,
  value: string,
): CredentialValues {
  const next = { ...values, [name]: value };
  if (name === 'service_account_json' && !values.project_id) {
    const projectId = parseKeyFile(value)?.project_id;
    if (typeof projectId === 'string') next.project_id = projectId;
  }
  return next;
}

/** Turns form text into the API shape, or reports which fields need attention. */
export function buildCredentials(
  provider: Provider,
  values: CredentialValues,
): { credentials: Credentials; errors: Record<string, string> } {
  const credentials: Credentials = {};
  const errors: Record<string, string> = {};
  for (const field of CREDENTIAL_FIELDS[provider]) {
    const value = (values[field.name] ?? '').trim();
    if (!value) {
      if (!field.optional) errors[field.name] = `${field.label} is required`;
    } else if (field.name === 'service_account_json') {
      const key = parseKeyFile(value);
      if (key) credentials[field.name] = key;
      else errors[field.name] = 'This is not valid JSON. Paste the whole key file.';
    } else if (field.boolean) {
      credentials[field.name] = value === 'true';
    } else if (field.number) {
      const { min, max = Infinity, message } = field.number;
      const number = Number(value);
      if (number >= min && number <= max) credentials[field.name] = number;
      else errors[field.name] = message;
    } else {
      credentials[field.name] = value;
    }
  }
  return { credentials, errors };
}
