/** PRISM FinOps — notification settings hooks. */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import * as notificationsApi from '@/lib/api/notifications';
import { queryKeys } from '@/lib/query/keys';
import { STALE_TIMES } from '@/lib/query/queryClient';
import { handleApiError } from '@/lib/utils/errors';
import type { NotificationChannel, UpdateNotificationSettings } from '@/types/notifications';

export function useNotifications(orgId: string) {
  return useQuery({
    queryKey: queryKeys.notifications(orgId),
    queryFn: () => notificationsApi.get(orgId),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.settings,
  });
}

export function useUpdateNotifications(orgId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (body: UpdateNotificationSettings) =>
      notificationsApi.update(orgId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.notifications(orgId) });
      toast.success('Notification settings saved');
    },
    onError: (error) => handleApiError(error),
  });
}

/** Sends a test message and reports what really happened. */
export function useTestChannel(orgId: string) {
  return useMutation({
    mutationFn: (channel: NotificationChannel) => notificationsApi.testChannel(orgId, channel),
    onSuccess: (result) => {
      if (result.ok) toast.success('Test message sent');
      else toast.error(result.error || 'Test message could not be sent');
    },
    onError: (error) => handleApiError(error),
  });
}
