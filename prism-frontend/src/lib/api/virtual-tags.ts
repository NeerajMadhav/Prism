/** PRISM FinOps — allocation rules API. */

import { apiClient } from '@/lib/api/client';
import type { AllocationRule, AllocationRuleInput } from '@/types/virtual-tags';

const path = (orgId: string) => `/orgs/${orgId}/virtual-tags`;

/** Rules in the order they apply. */
export async function list(orgId: string): Promise<AllocationRule[]> {
  const { data } = await apiClient.get<AllocationRule[]>(path(orgId));
  return data;
}

export async function create(orgId: string, body: AllocationRuleInput): Promise<AllocationRule> {
  const { data } = await apiClient.post<AllocationRule>(path(orgId), body);
  return data;
}

export async function update(
  orgId: string,
  ruleId: string,
  body: AllocationRuleInput,
): Promise<void> {
  await apiClient.put(`${path(orgId)}/${ruleId}`, body);
}

export async function remove(orgId: string, ruleId: string): Promise<void> {
  await apiClient.delete(`${path(orgId)}/${ruleId}`);
}
