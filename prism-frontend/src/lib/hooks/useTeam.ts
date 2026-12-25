/** PRISM FinOps — team membership hooks. */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import * as teamApi from '@/lib/api/team';
import { queryKeys } from '@/lib/query/keys';
import { STALE_TIMES } from '@/lib/query/queryClient';
import { handleApiError } from '@/lib/utils/errors';
import type { Role } from '@/types/api';
import type { InviteMemberRequest } from '@/types/team';

export function useTeam(orgId: string) {
  return useQuery({
    queryKey: queryKeys.team.members(orgId),
    queryFn: () => teamApi.listMembers(orgId),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.settings,
  });
}

export function useInvites(orgId: string, enabled: boolean) {
  return useQuery({
    queryKey: [...queryKeys.team.all(orgId), 'invites'],
    queryFn: () => teamApi.listInvites(orgId),
    enabled: Boolean(orgId) && enabled,
    staleTime: STALE_TIMES.accounts,
  });
}

/** Creates an invite, or renews an existing one when given its id. */
export function useSendInvite(orgId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: InviteMemberRequest | { inviteId: string }) =>
      'inviteId' in input
        ? teamApi.resendInvite(orgId, input.inviteId)
        : teamApi.inviteMember(orgId, input),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.team.all(orgId) });
      if (result.email_sent) toast.success('Invitation emailed');
    },
    onError: (error) => handleApiError(error),
  });
}

export function useRevokeInvite(orgId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (inviteId: string) => teamApi.revokeInvite(orgId, inviteId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.team.all(orgId) });
      toast.success('Invitation cancelled');
    },
    onError: (error) => handleApiError(error),
  });
}

export function useChangeMemberRole(orgId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ memberId, role }: { memberId: string; role: Role }) =>
      teamApi.changeRole(orgId, memberId, role),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.team.all(orgId) });
      toast.success('Role updated');
    },
    onError: (error) => handleApiError(error),
  });
}

export function useRemoveMember(orgId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (memberId: string) => teamApi.removeMember(orgId, memberId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.team.all(orgId) });
      toast.success('Member removed');
    },
    onError: (error) => handleApiError(error),
  });
}
