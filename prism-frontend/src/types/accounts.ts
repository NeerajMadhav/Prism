/** PRISM FinOps — cloud account and sync types (aligned to live backend). */

import type { Provider, SyncStatus } from '@/types/api';

export type { Provider, SyncStatus };

/** Normalized account used by UI components. */
export interface CloudAccount {
  id: string;
  name: string;
  provider: Provider;
  provider_account_id: string;
  status: string;
  last_sync_at: string | null;
  last_sync_status: SyncStatus;
  records_synced: number;
  data_as_of: string | null;
  /** Last day whose costs will not grow any more. */
  complete_through: string | null;
  /** How long this provider needs, in a sentence. */
  delay: string;
  error_message?: string;
  is_active: boolean;
  created_at: string;
}

/** Raw account payload from FastAPI. */
export interface BackendCloudAccount {
  id: string;
  provider: Provider;
  account_id: string;
  display_name: string;
  scope?: string;
  last_sync: string | null;
  last_sync_status: SyncStatus | string | null;
  last_sync_error?: string | null;
  last_sync_records?: number | null;
  data_as_of: string | null;
  complete_through?: string | null;
  delay?: string;
  is_active: boolean;
  created_at: string;
}

export interface SyncLog {
  id: string;
  account_id: string;
  started_at: string;
  completed_at?: string;
  status: SyncStatus;
  records_synced?: number;
  error_message?: string;
  duration_ms?: number;
}

/** Provider-specific secrets; the backend validates the shape. */
export type Credentials = Record<string, unknown>;

export interface ConnectRequest {
  provider: Provider;
  display_name: string;
  scope: string;
  credentials: Credentials;
}

/** Permissions to copy into the customer's own cloud. */
export interface ConnectionSetup {
  provider: Provider;
  external_id: string | null;
  warning: string | null;
  /** The provider's own pages where these steps are done. */
  links: { label: string; url: string }[];
  blocks: { title: string; help: string; code: string | null }[];
}

export interface ConnectResponse {
  id: string;
  provider: Provider;
  account_id: string;
  display_name: string;
  sync_task_id?: string;
  sync_mode?: 'queued' | 'inline';
}

export interface PermissionCheck {
  name: string;
  purpose: string;
  ok: boolean;
  error?: string | null;
}

/** Result of a connection test. `checks` is empty when the provider refused the sign-in itself. */
export interface ConnectionTest {
  ok: boolean;
  message: string;
  checks: PermissionCheck[];
}

export interface UpdateAccountRequest {
  display_name?: string;
  credentials?: Credentials;
}

export interface SyncResponse {
  sync_task_id?: string;
  task_id?: string;
  sync_mode?: 'queued' | 'inline';
  message?: string;
}
