/** PRISM FinOps — business metrics API. */

import { apiClient } from '@/lib/api/client';
import type { MetricInput, MetricValue, UnitCost } from '@/types/metrics';

const path = (orgId: string) => `/orgs/${orgId}/metrics`;

/** Every metric with its total and cost per unit for one month (YYYY-MM). */
export async function unitCosts(orgId: string, month: string): Promise<UnitCost[]> {
  const { data } = await apiClient.get<UnitCost[]>(`${path(orgId)}/unit-economics`, {
    params: { month },
  });
  return data;
}

export async function create(orgId: string, body: MetricInput): Promise<void> {
  await apiClient.post(path(orgId), body);
}

export async function update(orgId: string, metricId: string, body: MetricInput): Promise<void> {
  await apiClient.put(`${path(orgId)}/${metricId}`, body);
}

export async function remove(orgId: string, metricId: string): Promise<void> {
  await apiClient.delete(`${path(orgId)}/${metricId}`);
}

/** Entries of the last year, oldest first. */
export async function values(orgId: string, metricId: string): Promise<MetricValue[]> {
  const { data } = await apiClient.get<MetricValue[]>(`${path(orgId)}/${metricId}/values`, {
    params: { days: 366 },
  });
  return data;
}

/** One entry per day: entering a day again replaces its number. */
export async function setValue(orgId: string, metricId: string, body: MetricValue): Promise<void> {
  await apiClient.post(`${path(orgId)}/${metricId}/values`, { values: [body] });
}

export async function removeValue(orgId: string, metricId: string, date: string): Promise<void> {
  await apiClient.delete(`${path(orgId)}/${metricId}/values/${date}`);
}
