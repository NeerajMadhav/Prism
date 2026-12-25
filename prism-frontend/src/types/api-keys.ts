/** PRISM FinOps — API key types. */

export type ApiKeyScope = 'cost.read' | 'alerts.read' | 'reports.read';

export interface ApiKey {
  id: string;
  name: string;
  key_prefix: string;
  scopes: string[];
  created_at: string;
  last_used: string | null;
  revoked_at: string | null;
}

export interface CreateApiKeyRequest {
  name: string;
  scopes: ApiKeyScope[];
}

/** The only response that ever holds the key itself. */
export interface CreateApiKeyResponse {
  id: string;
  name: string;
  raw_key: string;
}
