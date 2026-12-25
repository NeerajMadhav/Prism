/** PRISM FinOps — business metric hooks. */

'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import * as metricsApi from '@/lib/api/metrics';
import { queryKeys } from '@/lib/query/keys';
import { handleApiError } from '@/lib/utils/errors';
import type { MetricInput, MetricValue } from '@/types/metrics';

export function useUnitCosts(orgId: string, month: string) {
  return useQuery({
    queryKey: [...queryKeys.metrics.unitEconomics(orgId), month],
    queryFn: () => metricsApi.unitCosts(orgId, month),
    enabled: Boolean(orgId),
  });
}

export function useMetricValues(orgId: string, metricId: string) {
  return useQuery({
    queryKey: queryKeys.metrics.values(orgId, metricId),
    queryFn: () => metricsApi.values(orgId, metricId),
  });
}

function useMetricChange<T>(orgId: string, change: (input: T) => Promise<void>, done: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.metrics.all(orgId) });
      toast.success(done);
    },
    onError: (error) => handleApiError(error),
  });
}

/** Creates the metric, or changes it when `metricId` is set. */
export function useSaveMetric(orgId: string, metricId?: string) {
  return useMetricChange(
    orgId,
    (body: MetricInput) =>
      metricId ? metricsApi.update(orgId, metricId, body) : metricsApi.create(orgId, body),
    metricId ? 'Metric saved' : 'Metric added',
  );
}

export function useRemoveMetric(orgId: string) {
  return useMetricChange(
    orgId,
    (metricId: string) => metricsApi.remove(orgId, metricId),
    'Metric deleted',
  );
}

export function useSetMetricValue(orgId: string, metricId: string) {
  return useMetricChange(
    orgId,
    (body: MetricValue) => metricsApi.setValue(orgId, metricId, body),
    'Number saved',
  );
}

export function useRemoveMetricValue(orgId: string, metricId: string) {
  return useMetricChange(
    orgId,
    (date: string) => metricsApi.removeValue(orgId, metricId, date),
    'Number deleted',
  );
}
