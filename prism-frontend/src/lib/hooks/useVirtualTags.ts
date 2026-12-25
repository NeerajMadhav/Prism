/** PRISM FinOps — allocation rule hooks. */

'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import * as rulesApi from '@/lib/api/virtual-tags';
import { queryKeys } from '@/lib/query/keys';
import { STALE_TIMES } from '@/lib/query/queryClient';
import { handleApiError } from '@/lib/utils/errors';
import type { AllocationRuleInput } from '@/types/virtual-tags';

export function useAllocationRules(orgId: string) {
  return useQuery({
    queryKey: queryKeys.virtualTags.rules(orgId),
    queryFn: () => rulesApi.list(orgId),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.settings,
  });
}

/** The server re-tags history in the background and then sends `virtual_tags.progress`. */
function useRuleChange<T>(orgId: string, change: (input: T) => Promise<unknown>, done: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.virtualTags.all(orgId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.costs.all(orgId) });
      toast.success(done);
    },
    onError: (error) => handleApiError(error),
  });
}

/** Adds a rule, or changes it when `ruleId` is set. */
export function useSaveRule(orgId: string, ruleId?: string) {
  return useRuleChange(
    orgId,
    (body: AllocationRuleInput): Promise<unknown> =>
      ruleId ? rulesApi.update(orgId, ruleId, body) : rulesApi.create(orgId, body),
    `${ruleId ? 'Rule saved' : 'Rule added'}. Past costs are being updated.`,
  );
}

export function useRemoveRule(orgId: string) {
  return useRuleChange(
    orgId,
    (ruleId: string) => rulesApi.remove(orgId, ruleId),
    'Rule deleted. Past costs are being updated.',
  );
}
