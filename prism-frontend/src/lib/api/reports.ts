/**
 * PRISM FinOps — monthly reports API module.
 *
 * Reports are HTML documents. The numbers of a finished month never change after it was emailed; the current month is rendered live. `month` is always `YYYY-MM`.
 */

import { apiClient } from '@/lib/api/client';
import type { MessageResponse } from '@/types/auth';
import type {
  ArchivedReport,
  ReportBranding,
  ReportConfig,
  UpdateBranding,
  UpdateReportConfig,
} from '@/types/reports';

const PDF_TIMEOUT_MS = 120_000;

/** Where a report comes from: the stored copy, or the live current month. */
export interface ReportRef {
  month: string;
  archived: boolean;
}

/** Fetches monthly report configuration. */
export async function get(orgId: string): Promise<ReportConfig> {
  const { data } = await apiClient.get<ReportConfig>(`/orgs/${orgId}/reports`);
  return data;
}

/** Updates monthly report configuration. */
export async function update(orgId: string, body: UpdateReportConfig): Promise<ReportConfig> {
  const { data } = await apiClient.put<ReportConfig>(`/orgs/${orgId}/reports`, body);
  return data;
}

/** Company name and logo shown on reports. */
export async function getBranding(orgId: string): Promise<ReportBranding> {
  const { data } = await apiClient.get<ReportBranding>(`/orgs/${orgId}/reports/branding`);
  return data;
}

export async function updateBranding(
  orgId: string,
  body: UpdateBranding,
): Promise<ReportBranding> {
  const { data } = await apiClient.put<ReportBranding>(`/orgs/${orgId}/reports/branding`, body);
  return data;
}

/** Lists stored reports, newest first. */
export async function listArchive(orgId: string): Promise<ArchivedReport[]> {
  const { data } = await apiClient.get<ArchivedReport[]>(`/orgs/${orgId}/reports/archive`);
  return data;
}

/** Creates (or refreshes, if it was not emailed yet) the stored report of a past month. */
export async function generate(orgId: string, month: string): Promise<void> {
  await apiClient.post(`/orgs/${orgId}/reports/archive/${month}`);
}

/** Returns the report's complete HTML document. */
export async function getHtml(orgId: string, ref: ReportRef): Promise<string> {
  const { data } = ref.archived
    ? await apiClient.get<{ html: string }>(`/orgs/${orgId}/reports/archive/${ref.month}`)
    : await apiClient.get<{ html: string }>(`/orgs/${orgId}/reports/preview`, {
        params: { month: ref.month },
      });
  return data.html;
}

/** Downloads the report as a PDF. */
export async function getPdf(orgId: string, ref: ReportRef): Promise<Blob> {
  const url = ref.archived
    ? `/orgs/${orgId}/reports/archive/${ref.month}/download.pdf`
    : `/orgs/${orgId}/reports/download.pdf`;
  const { data } = await apiClient.get<Blob>(url, {
    responseType: 'blob',
    params: ref.archived ? undefined : { month: ref.month },
    timeout: PDF_TIMEOUT_MS,
  });
  return data;
}

/** Emails a finished month's report. Without recipients, the scheduled list is used. */
export async function send(
  orgId: string,
  month: string,
  recipients: string[],
): Promise<MessageResponse> {
  const { data } = await apiClient.post<MessageResponse>(
    `/orgs/${orgId}/reports/archive/${month}/send`,
    { recipient_emails: recipients },
    { timeout: PDF_TIMEOUT_MS },
  );
  return data;
}
