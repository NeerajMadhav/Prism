/** PRISM FinOps — types for admin-only settings. */

export interface MailSettings {
  configured: boolean;
  /** The server has its own mail setup, used when the workspace has none. */
  server_mail: boolean;
  tenant_id: string | null;
  client_id: string | null;
  sender: string | null;
}

export interface MailSettingsInput {
  tenant_id: string;
  client_id: string;
  /** Leave out to keep the saved one. */
  client_secret?: string;
  sender: string;
}

export interface SsoSetup {
  providers: { key: 'google' | 'microsoft' | 'oidc'; enabled: boolean; redirect_uri: string }[];
  oidc_name: string;
  password_login: boolean;
  signup: boolean;
  allowed_domains: string[];
  auto_join: boolean;
  auto_join_role: string;
}

export interface ActivityEntry {
  id: string;
  actor: string | null;
  action: string;
  target: string | null;
  detail: string | null;
  ip: string | null;
  created_at: string;
}
