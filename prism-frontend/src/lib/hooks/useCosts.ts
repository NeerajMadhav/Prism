/** PRISM FinOps — cost analytics hooks. */

'use client';

import { useMutation, useQuery } from '@tanstack/react-query';

import * as costsApi from '@/lib/api/costs';
import { qk } from '@/lib/query/keys';
import { STALE_TIMES } from '@/lib/query/queryClient';
import { downloadBlob } from '@/lib/utils/download';
import { handleApiError } from '@/lib/utils/errors';
import type { CostQueryParams } from '@/types/costs';

export function useCostSummary(orgId: string | undefined, params?: CostQueryParams) {
  return useQuery({
    queryKey: qk.costs.summary(orgId ?? '', params),
    queryFn: () => costsApi.getSummary(orgId!, params),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.costs,
  });
}

export function useCostsByDay(orgId: string | undefined, params?: CostQueryParams) {
  return useQuery({
    queryKey: qk.costs.byDay(orgId ?? '', params),
    queryFn: () => costsApi.getByDay(orgId!, params),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.costs,
  });
}

export function useCostsByService(orgId: string | undefined, params?: CostQueryParams) {
  return useQuery({
    queryKey: qk.costs.byService(orgId ?? '', params),
    queryFn: () => costsApi.getByService(orgId!, params),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.costs,
  });
}

export function useCostsByTag(
  orgId: string | undefined,
  tagKey: string,
  params?: CostQueryParams,
) {
  return useQuery({
    queryKey: qk.costs.byTag(orgId ?? '', tagKey, params),
    queryFn: () => costsApi.getByTag(orgId!, tagKey, params),
    enabled: Boolean(orgId && tagKey),
    staleTime: STALE_TIMES.costs,
  });
}

export function useCostsByAccount(orgId: string | undefined, params?: CostQueryParams) {
  return useQuery({
    queryKey: qk.costs.byAccount(orgId ?? '', params),
    queryFn: () => costsApi.getByAccount(orgId!, params),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.costs,
  });
}

export function useTagKeys(orgId: string | undefined, params?: CostQueryParams) {
  return useQuery({
    queryKey: qk.costs.tagKeys(orgId ?? '', params),
    queryFn: () => costsApi.getTagKeys(orgId!, params),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.costs,
  });
}

/** Downloads the month's daily rows in FOCUS format. */
export function useExportCosts(orgId: string | undefined) {
  return useMutation({
    mutationFn: (params: CostQueryParams) => costsApi.exportCsv(orgId!, params),
    onSuccess: (blob, params) =>
      downloadBlob(blob, `prism-focus-${params.start?.slice(0, 7) ?? 'costs'}.csv`),
    onError: (error) => handleApiError(error),
  });
}

export function useTopServices(orgId: string | undefined, params?: CostQueryParams) {
  return useQuery({
    queryKey: qk.costs.topServices(orgId ?? '', params),
    queryFn: () => costsApi.getTopServices(orgId!, params),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.costs,
  });
}
