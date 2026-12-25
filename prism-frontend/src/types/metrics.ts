/** PRISM FinOps — business metrics: what the spend pays for, such as orders or users. */

export interface MetricInput {
  name: string;
  /** Singular, as in "cost per order". */
  unit: string;
}

export interface MetricValue {
  date: string;
  value: number;
}

export interface UnitCost {
  metric_id: string;
  metric_name: string;
  unit: string;
  metric_total: number;
  cloud_total: number;
  cost_per_unit: number | null;
}
