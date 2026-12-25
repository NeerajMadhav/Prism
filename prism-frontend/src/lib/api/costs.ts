/** PRISM FinOps — cost analytics API (normalized to UI types). */

import { apiClient } from '@/lib/api/client';
import { normalizePaginated, type BackendPaginated } from '@/lib/api/normalize';
import type { Provider } from '@/types/api';
import type {
  CostByAccount,
  CostByDay,
  CostByService,
  CostByTag,
  CostQueryParams,
  CostSummary,
  ProviderFreshness,
  TopService,
} from '@/types/costs';

interface BackendCostSummary {
  total_usd: number;
  total_amortized_usd?: number;
  /** Same number of complete days in both, so these two can be compared. */
  comparable_usd?: number;
  prev_month_total_usd?: number;
  change_pct?: number | null;
  freshness?: ProviderFreshness[];
  data_as_of?: string | null;
  view?: string;
  month?: string;
  by_provider?: Array<{ provider: Provider; total_usd: number; total_amortized_usd?: number }>;
}

interface BackendService {
  service: string;
  provider: Provider;
  total_usd: number;
  comparable_usd?: number;
  prev_month_usd?: number | null;
  change_pct?: number | null;
}

interface BackendTopService {
  service: string;
  provider: Provider;
  total_usd: number;
  rank: number;
}

interface BackendByDay {
  date?: string;
  day?: string;
  total_usd?: number;
  total?: number;
  by_provider?: Record<string, number>;
  pending?: Provider[];
}

interface BackendByDayEnvelope {
  days?: BackendByDay[];
  data?: BackendByDay[];
  providers?: string[];
  month?: string;
  timezone?: string;
  billing_day_basis?: string;
  data_as_of?: string | null;
}

interface BackendAccountCost {
  account_id: string;
  name: string;
  provider: Provider;
  is_active: boolean;
  total_usd: number;
  change_pct: number | null;
}

/** The filters every cost endpoint takes; the server works in whole months. */
function scope(params?: CostQueryParams) {
  return {
    view: params?.view,
    month: params?.start?.slice(0, 7),
    provider: params?.provider,
    account_id: params?.account_id,
  };
}

/** Fetches cost summary KPIs. */
export async function getSummary(orgId: string, params?: CostQueryParams): Promise<CostSummary> {
  const { data } = await apiClient.get<BackendCostSummary>(`/orgs/${orgId}/costs`, {
    params: scope(params),
  });
  const amortized = params?.view === 'amortized';
  const total = (amortized ? data.total_amortized_usd : data.total_usd) ?? 0;
  return {
    total,
    mom_pct: data.change_pct ?? null,
    mom_abs: (data.comparable_usd ?? 0) - (data.prev_month_total_usd ?? 0),
    data_as_of: data.data_as_of ?? null,
    freshness: data.freshness ?? [],
    currency: 'USD',
    by_provider: (data.by_provider ?? []).map((row) => ({
      provider: row.provider,
      total: (amortized ? row.total_amortized_usd : row.total_usd) ?? 0,
    })),
  };
}

/** Maps one backend day row into UI `CostByDay` (UTC calendar day, per provider). */
export function normalizeCostByDay(row: BackendByDay): CostByDay {
  const byProvider = { ...(row.by_provider ?? {}) } as Partial<Record<Provider, number>>;
  return {
    date: String(row.date ?? row.day ?? ''),
    total: Number(row.total_usd ?? row.total ?? 0),
    by_provider: byProvider,
    pending: row.pending ?? [],
  };
}

/** Fetches daily cost breakdown (UTC day buckets; AWS/Azure/GCP columns). */
export async function getByDay(orgId: string, params?: CostQueryParams): Promise<CostByDay[]> {
  const { data } = await apiClient.get<BackendByDay[] | BackendByDayEnvelope>(
    `/orgs/${orgId}/costs/by-day`,
    { params: scope(params) },
  );
  // Live FastAPI shape: `{ days: [...], providers, timezone: "UTC", ... }`
  const rows = Array.isArray(data) ? data : (data.days ?? data.data ?? []);
  return rows.map(normalizeCostByDay);
}

/** Fetches costs grouped by service. */
export async function getByService(
  orgId: string,
  params?: CostQueryParams,
): Promise<CostByService[]> {
  const { data } = await apiClient.get<BackendPaginated<BackendService> | BackendService[]>(
    `/orgs/${orgId}/costs/by-service`,
    { params: { ...scope(params), limit: 100 } },
  );
  return normalizePaginated(data).items.map((row) => ({
    service: row.service,
    provider: row.provider,
    total: row.total_usd,
    mom_pct: row.change_pct ?? null,
    mom_abs: row.prev_month_usd == null ? null : (row.comparable_usd ?? 0) - row.prev_month_usd,
    has_complete_days: Boolean(row.comparable_usd || row.prev_month_usd),
  }));
}

/** Spend per connected account. */
export async function getByAccount(
  orgId: string,
  params?: CostQueryParams,
): Promise<CostByAccount[]> {
  const { data } = await apiClient.get<BackendAccountCost[]>(`/orgs/${orgId}/costs/by-account`, {
    params: scope(params),
  });
  return data.map((row) => ({
    account_id: row.account_id,
    name: row.name,
    provider: row.provider,
    is_active: row.is_active,
    total: row.total_usd,
    mom_pct: row.change_pct,
  }));
}

/** Tag keys spend can be split by. */
export async function getTagKeys(orgId: string, params?: CostQueryParams): Promise<string[]> {
  const { data } = await apiClient.get<string[]>(`/orgs/${orgId}/costs/tag-keys`, {
    params: scope(params),
  });
  return data;
}

/** Spend per value of one tag; `tag_value` is null for spend without the tag. */
export async function getByTag(
  orgId: string,
  tagKey: string,
  params?: CostQueryParams,
): Promise<CostByTag[]> {
  const { data } = await apiClient.get<
    { tag_value: string | null; total_usd: number; pct_of_total: number }[]
  >(`/orgs/${orgId}/costs/by-tag`, { params: { ...scope(params), tag_key: tagKey } });
  return data.map((row) => ({
    tag_value: row.tag_value,
    total: row.total_usd,
    pct_of_total: row.pct_of_total,
  }));
}

/** Every daily cost row of the month as a FOCUS-format CSV. */
export async function exportCsv(orgId: string, params?: CostQueryParams): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(`/orgs/${orgId}/costs/export.csv`, {
    params: scope(params),
    responseType: 'blob',
    timeout: 120_000,
  });
  return data;
}

/** Fetches top services by spend. */
export async function getTopServices(
  orgId: string,
  params?: CostQueryParams,
): Promise<TopService[]> {
  const { data } = await apiClient.get<BackendTopService[]>(`/orgs/${orgId}/costs/top-services`, {
    params: scope(params),
  });
  return (data ?? []).map((row) => ({
    service: row.service,
    provider: row.provider,
    total: row.total_usd,
    mom_pct: null,
    rank: row.rank,
  }));
}
