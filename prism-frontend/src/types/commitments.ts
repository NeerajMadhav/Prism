/** PRISM FinOps — commitment types (as the backend sends them). */

import type { Provider } from '@/types/api';

export interface Commitment {
  id: string;
  provider: Provider;
  commitment_type: string;
  resource_type: string | null;
  arn_or_id: string | null;
  start_date: string | null;
  end_date: string | null;
  monthly_cost: number | null;
  utilization_pct: number | null;
  coverage_pct: number | null;
  status: string;
}

export interface CommitmentSummary {
  total_monthly_cost: number;
  avg_utilization_pct: number;
  avg_coverage_pct: number;
}
