/** PRISM FinOps — admin-only settings: workspace mailbox, sign-in setup, activity log. */

import { apiClient } from '@/lib/api/client';
import { normalizePaginated, type BackendPaginated } from '@/lib/api/normalize';
import type { Paginated } from '@/types/api';
import type { ActivityEntry, MailSettings, MailSettingsInput, SsoSetup } from '@/types/admin';
import type { ChannelTestResult } from '@/types/notifications';

const mailPath = (orgId: string) => `/orgs/${orgId}/notifications/mail`;

export async function getMail(orgId: string): Promise<MailSettings> {
  return (await apiClient.get<MailSettings>(mailPath(orgId))).data;
}

export async function updateMail(orgId: string, body: MailSettingsInput): Promise<MailSettings> {
  return (await apiClient.put<MailSettings>(mailPath(orgId), body)).data;
}

export async function removeMail(orgId: string): Promise<MailSettings> {
  return (await apiClient.delete<MailSettings>(mailPath(orgId))).data;
}

/** Sends a message to the signed-in admin. */
export async function testMail(orgId: string): Promise<ChannelTestResult> {
  return (await apiClient.post<ChannelTestResult>(`${mailPath(orgId)}/test`)).data;
}

export async function getSsoSetup(): Promise<SsoSetup> {
  return (await apiClient.get<SsoSetup>('/auth/sso-setup')).data;
}

export async function listActivity(
  orgId: string,
  page: number,
  limit: number,
): Promise<Paginated<ActivityEntry>> {
  const { data } = await apiClient.get<BackendPaginated<ActivityEntry>>(
    `/orgs/${orgId}/audit-log`,
    { params: { page, limit } },
  );
  return normalizePaginated(data);
}
