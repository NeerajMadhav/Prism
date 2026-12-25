/** PRISM FinOps — hooks for admin-only settings. */

'use client';

import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import * as adminApi from '@/lib/api/admin';
import { queryKeys } from '@/lib/query/keys';
import { handleApiError } from '@/lib/utils/errors';
import type { MailSettings, MailSettingsInput } from '@/types/admin';

export const ACTIVITY_PAGE_SIZE = 25;

export function useMailSettings(orgId: string) {
  return useQuery({
    queryKey: queryKeys.mail(orgId),
    queryFn: () => adminApi.getMail(orgId),
    enabled: Boolean(orgId),
  });
}

function useMailChange<T>(
  orgId: string,
  change: (input: T) => Promise<MailSettings>,
  done: string,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.mail(orgId), data);
      // Both show whether email works.
      void queryClient.invalidateQueries({ queryKey: queryKeys.notifications(orgId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.reports(orgId) });
      toast.success(done);
    },
    onError: (error) => handleApiError(error),
  });
}

export function useUpdateMail(orgId: string) {
  return useMailChange(
    orgId,
    (body: MailSettingsInput) => adminApi.updateMail(orgId, body),
    'Mailbox saved. Send a test to check it.',
  );
}

export function useRemoveMail(orgId: string) {
  return useMailChange(orgId, () => adminApi.removeMail(orgId), 'Mailbox removed');
}

export function useTestMail(orgId: string) {
  return useMutation({
    mutationFn: () => adminApi.testMail(orgId),
    onSuccess: ({ ok, error }) => {
      if (ok) toast.success('Test sent to your own address');
      else toast.error(error ?? 'The test did not work');
    },
    onError: (error) => handleApiError(error),
  });
}

export function useSsoSetup(enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.ssoSetup(),
    queryFn: adminApi.getSsoSetup,
    enabled,
  });
}

export function useActivity(orgId: string, page: number, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.activity(orgId, page),
    queryFn: () => adminApi.listActivity(orgId, page, ACTIVITY_PAGE_SIZE),
    enabled: Boolean(orgId) && enabled,
    placeholderData: keepPreviousData,
    staleTime: 0,
  });
}
