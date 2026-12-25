/**
 * PRISM FinOps — every provider PRISM can read, in one place.
 *
 * To add one: extend `Provider` in types/api.ts, add it here, give it a color in globals.css
 * (both themes) and its form fields in credentials.ts. The server side is described in
 * prism-backend/src/services/connectors/registry.py.
 */

import type { Provider } from '@/types/api';

interface ProviderInfo {
  label: string;
  /** How PRISM reads it, shown when choosing what to connect. */
  text: string;
}

// Also the stacking order in charts: neighbours stay distinguishable for color-blind readers.
export const PROVIDER_INFO: Record<Provider, ProviderInfo> = {
  azure: {
    label: 'Azure',
    text: 'Service principal with Cost Management Reader on a subscription.',
  },
  aws: {
    label: 'AWS',
    text: 'Read-only role that PRISM assumes. No access keys.',
  },
  gcp: {
    label: 'Google Cloud',
    text: 'Service account that reads your BigQuery billing export.',
  },
  snowflake: {
    label: 'Snowflake',
    text: 'Service user with key-pair sign-in that reads usage metadata.',
  },
  oracle: {
    label: 'Oracle Cloud',
    text: 'User with an API key that can only read usage reports.',
  },
  databricks: {
    label: 'Databricks',
    text: 'Service principal that reads the billing system tables.',
  },
  openai: {
    label: 'OpenAI',
    text: 'Admin key that reads your organization’s costs.',
  },
  anthropic: {
    label: 'Anthropic',
    text: 'Admin API key that reads your organization’s Claude costs.',
  },
};

export const ALL_PROVIDERS = Object.keys(PROVIDER_INFO) as Provider[];

/** Clouds, then data platforms, then AI: the order of the choice when adding a connection. */
export const PROVIDER_ORDER: Provider[] = [
  'aws',
  'azure',
  'gcp',
  'oracle',
  'snowflake',
  'databricks',
  'openai',
  'anthropic',
];

/** Type guard for providers this version of the app knows. */
export function isValidProvider(str: string): str is Provider {
  return Object.hasOwn(PROVIDER_INFO, str);
}

/** Chart and badge color, defined per theme in globals.css. Color follows the provider. */
export function getProviderColor(provider: string): string {
  return isValidProvider(provider) ? `var(--provider-${provider})` : 'var(--muted-foreground)';
}

export function getProviderLabel(provider: string): string {
  return isValidProvider(provider) ? PROVIDER_INFO[provider].label : provider;
}
