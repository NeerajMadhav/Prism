/** PRISM FinOps — WebSocket connection + cache invalidation. */

'use client';

import { useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { toast } from 'sonner';

import { getAccessToken, onAccessTokenUpdated } from '@/lib/auth/tokens';
import { clientLogger } from '@/lib/observability/logger';
import { qk } from '@/lib/query/keys';
import { useAuthStore } from '@/lib/store/authStore';
import { useWsStore } from '@/lib/store/wsStore';
import { wsClient } from '@/lib/ws/wsClient';
import type { WsEventType } from '@/types/ws';

/** Data each server event makes stale; the matching queries refetch at once. */
const STALE_AFTER: Partial<Record<WsEventType, ((orgId: string) => readonly unknown[])[]>> = {
  'sync.started': [qk.accounts.all],
  'sync.complete': [
    qk.accounts.all,
    qk.costs.all,
    qk.caps.all,
    qk.alerts.all,
    qk.forecasts.all,
    qk.recommendations.all,
    qk.resources.all,
    qk.commitments.all,
    qk.scorecard.all,
    qk.reports,
  ],
  'sync.failed': [qk.accounts.all, qk.alerts.all],
  'alert.fired': [qk.alerts.all, qk.caps.all],
  'recommendation.new': [qk.recommendations.all],
  'forecast.updated': [qk.forecasts.all],
  'report.ready': [qk.reports],
  'virtual_tags.progress': [qk.costs.all, qk.virtualTags.all],
};

export function useWebSocket() {
  const orgId = useAuthStore((s) => s.org?.id);
  const setConnected = useWsStore((s) => s.setConnected);
  const setLastSync = useWsStore((s) => s.setLastSync);
  const queryClient = useQueryClient();

  useEffect(() => {
    const token = getAccessToken();
    if (!token || !orgId) return;

    wsClient.connect(token);

    const unsubToken = onAccessTokenUpdated((next) => {
      wsClient.updateToken(next);
    });

    const unsub = wsClient.subscribe((event) => {
      if (event.event === 'connected') {
        setConnected(true);
        clientLogger.info('ws_connected', { org_id: orgId });
        return;
      }
      switch (event.event) {
        case 'sync.complete':
          setLastSync(event.data);
          toast.success(`${event.data.account_name} synced`, {
            description: `${event.data.records.toLocaleString()} cost records updated`,
          });
          break;
        case 'sync.failed':
          toast.error(`${event.data.account_name} could not sync`, {
            description: event.data.error,
          });
          break;
        case 'alert.fired':
          toast.warning(event.data.message);
          break;
        case 'report.ready':
          toast.success('A new monthly report is ready');
          break;
      }
      for (const key of STALE_AFTER[event.event] ?? []) {
        void queryClient.invalidateQueries({ queryKey: key(orgId) });
      }
    });

    return () => {
      unsub();
      unsubToken();
      wsClient.disconnect();
      setConnected(false);
    };
  }, [orgId, queryClient, setConnected, setLastSync]);
}
