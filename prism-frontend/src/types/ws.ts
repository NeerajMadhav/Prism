/** PRISM FinOps — WebSocket event types. */

import type { Provider } from '@/types/api';

export interface SyncEventData {
  provider: Provider;
  account_id: string;
  account_name: string;
}

export interface SyncCompleteData extends SyncEventData {
  records: number;
  duration_ms: number;
}

interface WsEventData {
  connected: Record<string, unknown>;
  ping: Record<string, unknown>;
  'sync.started': SyncEventData;
  'sync.complete': SyncCompleteData;
  'sync.failed': SyncEventData & { error: string };
  'alert.fired': { id: string; type: string; severity: string; message: string };
  'recommendation.new': { count: number; top_savings: number };
  'forecast.updated': { provider: string; projected_total: number; will_breach: boolean };
  'report.ready': { month: string };
  'virtual_tags.progress': { processed: number; updated: number };
}

export type WsEventType = keyof WsEventData;

/** Discriminated by `event`, so checking the name narrows `data`. */
export type WsEvent = {
  [E in WsEventType]: { event: E; org_id: string; timestamp: string; data: WsEventData[E] };
}[WsEventType];
