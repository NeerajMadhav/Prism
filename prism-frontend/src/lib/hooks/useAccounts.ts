/** PRISM FinOps — cloud accounts hooks. */

'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import * as accountsApi from '@/lib/api/accounts';
import { qk } from '@/lib/query/keys';
import { STALE_TIMES } from '@/lib/query/queryClient';
import { handleApiError } from '@/lib/utils/errors';
import type {
  ConnectRequest,
  Provider,
  SyncStatus,
  UpdateAccountRequest,
} from '@/types/accounts';

/** True while a sync is queued or running. */
export function isSyncing(status: SyncStatus): boolean {
  return status === 'pending' || status === 'running';
}

export function useAccounts(orgId: string | undefined) {
  return useQuery({
    queryKey: qk.accounts.list(orgId ?? ''),
    queryFn: () => accountsApi.list(orgId!),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.accounts,
    // Live updates arrive by WebSocket; poll while a sync runs in case the socket is down.
    refetchInterval: (query) =>
      query.state.data?.items.some((a) => isSyncing(a.last_sync_status)) ? 5_000 : false,
  });
}

export function useAccount(orgId: string | undefined, accountId: string | undefined) {
  return useQuery({
    queryKey: qk.accounts.detail(orgId ?? '', accountId ?? ''),
    queryFn: () => accountsApi.get(orgId!, accountId!),
    enabled: Boolean(orgId && accountId),
    refetchInterval: (query) =>
      query.state.data && isSyncing(query.state.data.last_sync_status) ? 5_000 : false,
  });
}

export function useSyncLogs(
  orgId: string | undefined,
  accountId: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: qk.accounts.syncLogs(orgId ?? '', accountId ?? ''),
    queryFn: () => accountsApi.getSyncLogs(orgId!, accountId!),
    enabled: Boolean(orgId && accountId && enabled),
    refetchInterval: (query) =>
      query.state.data?.items.some((log) => isSyncing(log.status)) ? 5_000 : false,
  });
}

export function useConnectAccount(orgId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ConnectRequest) => accountsApi.connect(orgId!, body),
    // Errors are shown next to the form, which keeps what the user typed.
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.accounts.all(orgId!) });
    },
  });
}

export function useTriggerSync(orgId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (accountId: string) => accountsApi.sync(orgId!, accountId),
    onSuccess: () => {
      toast.success('Sync started');
      void queryClient.invalidateQueries({ queryKey: qk.accounts.all(orgId!) });
    },
    onError: (error) => handleApiError(error),
  });
}

export function useSyncAll(orgId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => accountsApi.syncAll(orgId!),
    onSuccess: ({ started }) => {
      toast.success(started > 0 ? `Syncing ${started} accounts` : 'Everything is already syncing');
      void queryClient.invalidateQueries({ queryKey: qk.accounts.all(orgId!) });
    },
    onError: (error) => handleApiError(error),
  });
}

/** The caller shows the result: it can list several missing permissions. */
export function useTestConnection(orgId: string | undefined) {
  return useMutation({
    mutationFn: (accountId: string) => accountsApi.test(orgId!, accountId),
  });
}

export function useConnectionSetup(orgId: string | undefined, provider: Provider) {
  return useQuery({
    queryKey: [...qk.accounts.all(orgId ?? ''), 'setup', provider],
    queryFn: () => accountsApi.getSetup(orgId!, provider),
    enabled: Boolean(orgId),
    staleTime: Infinity,
  });
}

export function useUpdateAccount(orgId: string | undefined, accountId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateAccountRequest) => accountsApi.update(orgId!, accountId, body),
    // Errors are shown in the form.
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.accounts.all(orgId!) });
      toast.success('Connection saved');
    },
  });
}

export function useRemoveAccount(orgId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (accountId: string) => accountsApi.remove(orgId!, accountId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.root });
      toast.success('Connection deleted');
    },
    onError: (error) => handleApiError(error),
  });
}
