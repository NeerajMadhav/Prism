/** PRISM FinOps — notification channel settings (as the backend sends them). */

export type ThresholdKey =
  | 'alert_threshold_75'
  | 'alert_threshold_90'
  | 'alert_threshold_100'
  | 'alert_threshold_125'
  | 'alert_threshold_150';

export type NotificationChannel = 'email' | 'teams' | 'slack';

export interface NotificationSettings extends Record<ThresholdKey, boolean> {
  alert_emails: string[];
  /** Masked by the server; only tells whether a webhook is set. */
  teams_webhook_url: string | null;
  slack_webhook_url: string | null;
  email_configured: boolean;
}

export type UpdateNotificationSettings = Partial<Omit<NotificationSettings, 'email_configured'>>;

export interface ChannelTestResult {
  ok: boolean;
  error?: string | null;
}
