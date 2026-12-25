/** PRISM FinOps — outbound webhook types. */

export interface OutboundWebhook {
  id: string;
  url: string;
  events: string[];
  is_active: boolean;
  created_at: string;
}

export interface CreateWebhookRequest {
  url: string;
  events: string[];
}

/** The only response that ever holds the signing secret. */
export interface CreateWebhookResponse {
  id: string;
  signing_secret: string;
}

export interface UpdateWebhookRequest {
  url?: string;
  is_active?: boolean;
}

export interface WebhookTestResult {
  ok: boolean;
  status_code: number | null;
  error: string | null;
}
