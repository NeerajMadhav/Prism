/** PRISM FinOps — FinOps health scorecard types (as the backend sends them). */

export interface ScorecardMetric {
  name: string;
  score: number;
  weight: number;
  current_value: number;
  target_value: number;
  status: 'green' | 'yellow' | 'red';
}

export interface Scorecard {
  overall_score: number;
  grade: string;
  metrics: ScorecardMetric[];
  computed_at: string;
}
