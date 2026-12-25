/** PRISM FinOps — monthly report types. */

export interface ReportConfig {
  is_active: boolean;
  recipient_emails: string[];
  send_day: number;
  next_send: string | null;
  last_sent: string | null;
  last_error: string | null;
  email_configured: boolean;
  include_recommendations: boolean;
  include_finops_scorecard: boolean;
  include_commitments: boolean;
  include_unit_economics: boolean;
}

export type UpdateReportConfig = Partial<
  Omit<ReportConfig, 'next_send' | 'last_sent' | 'last_error' | 'email_configured'>
>;

/** Who the report is from. `logo` is a data URL. */
export interface ReportBranding {
  company_name: string;
  logo: string | null;
}

/** `logo` is base64 without the data URL prefix; omitted keeps the current one, null removes it. */
export interface UpdateBranding {
  company_name: string;
  logo?: string | null;
}

/** A stored report for a month that has ended. */
export interface ArchivedReport {
  month: string;
  month_label: string;
  total_usd: number;
  generated_at: string;
  emailed_at: string | null;
  emailed_to: string[] | null;
}
