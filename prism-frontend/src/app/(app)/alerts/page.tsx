/** PRISM FinOps — alert inbox: active, snoozed, acknowledged. */

'use client';

import { BellRing } from 'lucide-react';
import Link from 'next/link';
import { useState } from 'react';

import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Pagination } from '@/components/common/Pagination';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { SeverityBadge } from '@/components/common/SeverityBadge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { ROUTES } from '@/lib/constants/routes';
import { useAcknowledge, useAlerts, useSnooze } from '@/lib/hooks/useAlerts';
import { useOrg } from '@/lib/hooks/useOrg';
import { formatDate, formatRelative } from '@/lib/utils/dates';
import type { AlertStatus } from '@/types/alerts';

const PAGE_SIZE = 20;
const TABS: { value: AlertStatus; label: string; empty: string }[] = [
  { value: 'active', label: 'Active', empty: 'Nothing needs attention right now.' },
  { value: 'snoozed', label: 'Snoozed', empty: 'Snoozed alerts wait here, then become active again.' },
  { value: 'acknowledged', label: 'Acknowledged', empty: 'Alerts someone has dealt with are kept here.' },
];
const SNOOZE_DAYS = [1, 7, 30];
const TYPE_LABELS: Record<string, string> = {
  cap_threshold: 'Budget',
  forecast_breach: 'Forecast',
  spend_acceleration: 'Fast increase',
  sync_failure: 'Sync problem',
  commitment_expiry: 'Commitment ending',
  unused_commitment: 'Unused commitment',
};

function snoozeUntil(days: number): string {
  return new Date(Date.now() + days * 86_400_000).toISOString();
}

export default function AlertsPage() {
  const org = useOrg();
  const orgId = org?.id ?? '';
  const [status, setStatus] = useState<AlertStatus>('active');
  const [page, setPage] = useState(1);
  const query = useAlerts(orgId, { status, page, size: PAGE_SIZE });
  const acknowledge = useAcknowledge(orgId);
  const snooze = useSnooze(orgId);
  const busy = acknowledge.isPending || snooze.isPending;

  return (
    <>
      <PageHeader
        title="Alerts"
        description="Budgets, forecasts, sudden increases, failed syncs and ending commitments."
        actions={
          <RoleGate minRole="admin">
            <Button variant="outline" render={<Link href={ROUTES.settingsNotifications} />}>
              Where alerts are sent
            </Button>
          </RoleGate>
        }
      />
      <Tabs
        value={status}
        onValueChange={(value) => {
          setStatus(value as AlertStatus);
          setPage(1);
        }}
        className="mb-4"
      >
        <TabsList>
          {TABS.map((tab) => (
            <TabsTrigger key={tab.value} value={tab.value}>
              {tab.label}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
      <QueryView
        query={query}
        skeleton="table"
        isEmpty={(data) => data.items.length === 0}
        empty={
          <Panel>
            <EmptyState
              icon={BellRing}
              title={`No ${status} alerts`}
              message={TABS.find((tab) => tab.value === status)?.empty}
            />
          </Panel>
        }
      >
        {(data) => (
          <Panel flush>
            <ul className="divide-y">
              {data.items.map((alert) => (
                <li key={alert.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                      <SeverityBadge severity={alert.severity} />
                      <span>{TYPE_LABELS[alert.type] ?? alert.type.replaceAll('_', ' ')}</span>
                      <time
                        dateTime={alert.triggered_at}
                        title={formatDate(alert.triggered_at, org?.timezone ?? 'UTC', 'PPpp')}
                      >
                        {formatRelative(alert.triggered_at)}
                      </time>
                      {alert.status === 'snoozed' && alert.snoozed_until ? (
                        <span>Active again {formatRelative(alert.snoozed_until)}</span>
                      ) : null}
                    </div>
                    <p className="mt-1.5 text-sm">{alert.message}</p>
                  </div>
                  {alert.status === 'acknowledged' ? null : (
                    <RoleGate minRole="editor">
                      <div className="flex shrink-0 gap-2">
                        {alert.status === 'active' ? (
                          <DropdownMenu>
                            <DropdownMenuTrigger
                              render={<Button size="sm" variant="outline" disabled={busy} />}
                            >
                              Snooze
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end">
                              {SNOOZE_DAYS.map((days) => (
                                <DropdownMenuItem
                                  key={days}
                                  onClick={() =>
                                    snooze.mutate({ alertId: alert.id, until: snoozeUntil(days) })
                                  }
                                >
                                  {days === 1 ? '1 day' : `${days} days`}
                                </DropdownMenuItem>
                              ))}
                            </DropdownMenuContent>
                          </DropdownMenu>
                        ) : null}
                        <Button
                          size="sm"
                          disabled={busy}
                          onClick={() => acknowledge.mutate(alert.id)}
                        >
                          Acknowledge
                        </Button>
                      </div>
                    </RoleGate>
                  )}
                </li>
              ))}
            </ul>
            {data.total > PAGE_SIZE ? (
              <Pagination
                page={page}
                size={PAGE_SIZE}
                total={data.total}
                onPageChange={setPage}
                className="border-t px-5 py-3"
              />
            ) : null}
          </Panel>
        )}
      </QueryView>
    </>
  );
}
