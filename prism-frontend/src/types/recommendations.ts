/** PRISM FinOps — optimization recommendation types. */

import type { Paginated, Provider } from '@/types/api';

export type RecStatus = 'open' | 'implemented' | 'rejected' | 'archived';

export type RecConfidence = 'high' | 'medium' | 'low';

export interface Recommendation {
  id: string;
  title: string;
  description: string;
  /** Absent when the advice covers the whole organization. */
  provider?: Provider;
  account_name?: string;
  region?: string;
  service: string;
  type: string;
  estimated_savings_monthly: number;
  confidence: RecConfidence;
  status: RecStatus;
  created_at: string;
  resolved_at?: string;
}

export interface RecommendationListParams {
  status?: RecStatus;
  provider?: Provider;
  page?: number;
  size?: number;
}

/** A page of recommendations plus the total of everything still open. */
export interface RecommendationPage extends Paginated<Recommendation> {
  open_savings: number;
}
