/** PRISM FinOps — recommendations API (normalized to UI types). */

import { apiClient } from '@/lib/api/client';
import { normalizePaginated, type BackendPaginated } from '@/lib/api/normalize';
import type { Provider } from '@/types/api';
import type {
  RecConfidence,
  RecStatus,
  Recommendation,
  RecommendationListParams,
  RecommendationPage,
} from '@/types/recommendations';

interface BackendRecommendation {
  id: string;
  type: string;
  title: string;
  description?: string | null;
  savings_usd?: number;
  confidence?: string | null;
  status: string;
  created_at: string;
  metadata?: { provider?: string; region?: string; service?: string };
  provider?: string | null;
  account_name?: string | null;
  service?: string;
  region?: string;
}

function asConfidence(value: string | null | undefined): RecConfidence {
  if (value === 'high' || value === 'medium' || value === 'low') return value;
  return 'medium';
}

function asStatus(value: string): RecStatus {
  if (
    value === 'open' ||
    value === 'implemented' ||
    value === 'rejected' ||
    value === 'archived'
  ) {
    return value;
  }
  return 'open';
}

/** Maps backend recommendation rows into UI `Recommendation`. */
export function normalizeRecommendation(row: BackendRecommendation): Recommendation {
  const meta = row.metadata ?? {};
  const provider = (row.provider ?? meta.provider ?? undefined) as Provider | undefined;
  return {
    id: row.id,
    title: row.title,
    description: row.description ?? '',
    provider,
    account_name: row.account_name ?? undefined,
    region: row.region ?? meta.region,
    service: row.service ?? meta.service ?? row.type,
    type: row.type,
    estimated_savings_monthly: row.savings_usd ?? 0,
    confidence: asConfidence(row.confidence),
    status: asStatus(row.status),
    created_at: row.created_at,
  };
}

/** Lists optimization recommendations. */
export async function list(
  orgId: string,
  params?: RecommendationListParams,
): Promise<RecommendationPage> {
  const { data } = await apiClient.get<
    BackendPaginated<BackendRecommendation> & { open_savings_usd: number }
  >(`/orgs/${orgId}/recommendations`, {
    params: {
      status: params?.status,
      provider: params?.provider,
      page: params?.page,
      limit: params?.size,
    },
  });
  const page = normalizePaginated(data);
  return {
    ...page,
    items: page.items.map(normalizeRecommendation),
    open_savings: data.open_savings_usd,
  };
}

/** Recomputes recommendations from the stored cost data. */
export async function refresh(orgId: string): Promise<{ created: number }> {
  const { data } = await apiClient.post<{ created: number }>(
    `/orgs/${orgId}/recommendations/refresh`,
  );
  return data;
}

/** Updates recommendation workflow status. */
export async function updateStatus(
  orgId: string,
  recId: string,
  status: RecStatus,
): Promise<void> {
  await apiClient.put(`/orgs/${orgId}/recommendations/${recId}/status`, { status });
}
