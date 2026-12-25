/** PRISM FinOps — cost analytics types. */

import type { Provider } from '@/types/api';

export type CostView = 'unblended' | 'amortized';

export interface CostQueryParams {
  start?: string;
  end?: string;
  provider?: Provider;
  view?: CostView;
  account_id?: string;
}

/** Up to which day of the viewed month a provider's costs are complete. */
export interface ProviderFreshness {
  provider: Provider;
  complete_through: string | null;
  is_complete: boolean;
  /** How long this provider needs, in a sentence. */
  delay: string;
}

export interface CostSummary {
  total: number;
  mom_pct: number | null;
  mom_abs: number | null;
  data_as_of: string | null;
  freshness: ProviderFreshness[];
  currency: string;
  by_provider: { provider: Provider; total: number }[];
}

export interface CostByDay {
  date: string;
  total: number;
  by_provider: Partial<Record<Provider, number>>;
  /** Providers whose costs for this day are missing or can still rise. */
  pending: Provider[];
}

export interface CostByService {
  service: string;
  provider: Provider;
  total: number;
  mom_pct: number | null;
  mom_abs: number | null;
  /** False until a day of the month is complete. */
  has_complete_days: boolean;
}

export interface CostByAccount {
  account_id: string;
  name: string;
  provider: Provider;
  is_active: boolean;
  total: number;
  mom_pct: number | null;
}

export interface CostByTag {
  /** Null for spend that nobody is assigned yet. */
  tag_value: string | null;
  total: number;
  pct_of_total: number;
}

export interface TopService {
  service: string;
  provider: Provider;
  total: number;
  mom_pct: number | null;
  rank: number;
}
