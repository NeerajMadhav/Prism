/** PRISM FinOps — notification settings API module. */

import { apiClient } from '@/lib/api/client';
import type {
  ChannelTestResult,
  NotificationChannel,
  NotificationSettings,
  UpdateNotificationSettings,
} from '@/types/notifications';

/** Fetches notification channel settings. */
export async function get(orgId: string): Promise<NotificationSettings> {
  const { data } = await apiClient.get<NotificationSettings>(
    `/orgs/${orgId}/notifications`,
  );
  return data;
}

/** Updates notification channel settings. */
export async function update(
  orgId: string,
  body: UpdateNotificationSettings,
): Promise<NotificationSettings> {
  const { data } = await apiClient.put<NotificationSettings>(
    `/orgs/${orgId}/notifications`,
    body,
  );
  return data;
}

/** Sends a test message through one channel. */
export async function testChannel(
  orgId: string,
  channel: NotificationChannel,
): Promise<ChannelTestResult> {
  const { data } = await apiClient.post<ChannelTestResult>(
    `/orgs/${orgId}/notifications/test/${channel}`,
  );
  return data;
}
