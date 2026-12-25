/** PRISM FinOps — alerts API (normalized to UI types). */

import { apiClient } from '@/lib/api/client';
import { normalizePaginated, type BackendPaginated } from '@/lib/api/normalize';
import type { Paginated } from '@/types/api';
import type {
  Alert,
  AlertCountResponse,
  AlertListParams,
  AlertStatus,
  BackendAlert,
  SnoozeRequest,
} from '@/types/alerts';

function deriveStatus(row: BackendAlert): AlertStatus {
  if (row.acknowledged_at) {
    return 'acknowledged';
  }
  if (row.snoozed_until && new Date(row.snoozed_until).getTime() > Date.now()) {
    return 'snoozed';
  }
  return 'active';
}

/** Maps backend alert rows into UI `Alert`. */
export function normalizeAlert(row: BackendAlert): Alert {
  return {
    id: row.id,
    type: row.type,
    status: deriveStatus(row),
    scope: row.scope ?? undefined,
    scope_value: row.scope_value ?? undefined,
    severity: row.severity,
    message: row.message,
    cap_id: row.cap_id ?? undefined,
    threshold_pct: row.threshold_percent ?? undefined,
    triggered_at: row.triggered_at,
    snoozed_until: row.snoozed_until,
    acknowledged_at: row.acknowledged_at,
    acknowledged_by: row.acknowledged_by ?? undefined,
  };
}

/** Lists alerts with optional filters mapped to backend query params. */
export async function list(
  orgId: string,
  params?: AlertListParams,
): Promise<Paginated<Alert>> {
  const query: Record<string, string | number | boolean> = {};
  if (params?.page) query.page = params.page;
  if (params?.size) query.limit = params.size;
  if (params?.type) query.type = params.type;
  if (params?.status) query.status = params.status;

  const { data } = await apiClient.get<BackendPaginated<BackendAlert>>(
    `/orgs/${orgId}/alerts`,
    { params: query },
  );
  const page = normalizePaginated(data);
  return { ...page, items: page.items.map(normalizeAlert) };
}

/** Acknowledges an alert. */
export async function acknowledge(orgId: string, alertId: string): Promise<Alert> {
  const { data } = await apiClient.post<BackendAlert>(
    `/orgs/${orgId}/alerts/${alertId}/acknowledge`,
  );
  return normalizeAlert(data);
}

/** Snoozes an alert until a datetime (backend field: snooze_until). */
export async function snooze(
  orgId: string,
  alertId: string,
  body: SnoozeRequest,
): Promise<Alert> {
  const { data } = await apiClient.post<BackendAlert>(
    `/orgs/${orgId}/alerts/${alertId}/snooze`,
    { snooze_until: body.until },
  );
  return normalizeAlert(data);
}

/** Returns the number of active alerts. */
export async function count(orgId: string): Promise<AlertCountResponse> {
  const { data } = await apiClient.get<AlertCountResponse>(`/orgs/${orgId}/alerts/count`);
  return data;
}
