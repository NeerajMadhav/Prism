/** PRISM FinOps — dashboard: this month's spend, where it goes, and what needs attention. */

'use client';

import { Cloud } from 'lucide-react';
import Link from 'next/link';

import { BarList } from '@/components/charts/BarList';
import { DailySpendChart } from '@/components/charts/DailySpendChart';
import { DataCard } from '@/components/common/DataCard';
import { DataFreshness } from '@/components/common/DataFreshness';
import { DeltaBadge } from '@/components/common/DeltaBadge';
import { EmptyState } from '@/components/common/EmptyState';
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import { SeverityBadge } from '@/components/common/SeverityBadge';
import { SyncBadge } from '@/components/common/SyncBadge';
import { SetupChecklist } from '@/components/onboarding/SetupChecklist';
import { Button } from '@/components/ui/button';
import { ROUTES } from '@/lib/constants/routes';
import { useAccounts } from '@/lib/hooks/useAccounts';
import { useAlerts, useAlertsCount } from '@/lib/hooks/useAlerts';
import { useCostsByDay, useCostSummary, useTopServices } from '@/lib/hooks/useCosts';
import { useForecasts } from '@/lib/hooks/useForecasts';
import { useOrg } from '@/lib/hooks/useOrg';
import { useRecommendations } from '@/lib/hooks/useRecommendations';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import { monthEndTotal } from '@/lib/utils/forecast';
import { formatUsd } from '@/lib/utils/currency';
import { currentMonth, formatMonth, formatRelative } from '@/lib/utils/dates';
import { getProviderColor } from '@/lib/utils/providers';

function ViewAll({ href, label }: { href: string; label: string }) {
  return (
    <Button variant="ghost" size="sm" render={<Link href={href} aria-label={label} />}>
      View all
    </Button>
  );
}

export default function DashboardPage() {
  const orgId = useOrg()?.id ?? '';
  const isAdmin = useIsAtLeast('admin');
  const summary = useCostSummary(orgId);
  const byDay = useCostsByDay(orgId);
  const services = useTopServices(orgId);
  const accounts = useAccounts(orgId);
  const forecasts = useForecasts(orgId);
  const alertCount = useAlertsCount(orgId);
  const alerts = useAlerts(orgId, { status: 'active', size: 4 });
  const recommendations = useRecommendations(orgId, { status: 'open', size: 4 });

  const forecast =
    forecasts.data && summary.data ? monthEndTotal(forecasts.data, summary.data.by_provider) : null;
  const breaching = forecasts.data?.filter((row) => row.will_breach).length ?? 0;

  return (
    <>
      <PageHeader
        title="Dashboard"
        description={`${formatMonth(currentMonth())} to date, in US dollars`}
      />
      <div className="space-y-6">
        {isAdmin ? <SetupChecklist orgId={orgId} /> : null}
        <QueryView
          query={accounts}
          skeleton="kpi-row"
          isEmpty={(data) => data.items.length === 0}
          empty={
            isAdmin ? null : (
              <Panel>
                <EmptyState
                  icon={Cloud}
                  title="No cloud account connected yet"
                  message="Costs appear here once an admin connects one."
                />
              </Panel>
            )
          }
        >
          {(accountPage) => (
            <>
              <DataFreshness rows={summary.data?.freshness} />
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <DataCard
                  title="Spend this month"
                  value={summary.data ? formatUsd(summary.data.total) : '–'}
                  subtitle={
                    summary.data?.mom_pct != null ? (
                      <span className="flex items-center gap-1.5">
                        <DeltaBadge pct={summary.data.mom_pct} />
                        vs same days last month
                      </span>
                    ) : summary.data ? (
                      'So far, no complete day to compare yet'
                    ) : null
                  }
                />
                <DataCard
                  title="Forecast for month end"
                  value={forecast === null ? '–' : formatUsd(forecast)}
                  subtitle={
                    forecast === null
                      ? 'Needs a few days of data'
                      : breaching > 0
                        ? 'Expected to exceed a budget'
                        : 'Based on complete days only'
                  }
                />
                <DataCard
                  title="Possible savings"
                  value={
                    recommendations.data
                      ? `${formatUsd(recommendations.data.open_savings, true)}/mo`
                      : '–'
                  }
                  subtitle={`${recommendations.data?.total ?? 0} open recommendations`}
                />
                <DataCard
                  title="Active alerts"
                  value={alertCount.data?.active ?? '–'}
                  subtitle={
                    alertCount.data?.active === 0 ? 'Nothing needs attention' : 'Need a decision'
                  }
                />
              </div>

              <div className="grid gap-6 lg:grid-cols-3">
                <div className="min-w-0 lg:col-span-2">
                  <QueryView query={byDay} skeleton="chart">
                    {(days) => <DailySpendChart days={days} />}
                  </QueryView>
                </div>
                <Panel title="Spend by provider">
                  <QueryView
                    query={summary}
                    isEmpty={(data) => data.by_provider.length === 0}
                    empty={
                      <p className="text-sm text-muted-foreground">No spend this month yet.</p>
                    }
                  >
                    {(data) => (
                      <BarList
                        share
                        items={[...data.by_provider]
                          .sort((a, b) => b.total - a.total)
                          .map((row) => ({
                            key: row.provider,
                            label: <ProviderBadge provider={row.provider} />,
                            value: row.total,
                            color: getProviderColor(row.provider),
                          }))}
                      />
                    )}
                  </QueryView>
                </Panel>
              </div>

              <div className="grid gap-6 lg:grid-cols-2">
                <Panel
                  title="Top savings"
                  actions={
                    <ViewAll href={ROUTES.recommendations} label="View all recommendations" />
                  }
                  flush
                >
                  <QueryView
                    query={recommendations}
                    isEmpty={(data) => data.items.length === 0}
                    empty={
                      <EmptyState
                        title="No savings found"
                        message="Checked after every sync and once a day."
                        className="py-8"
                      />
                    }
                  >
                    {(data) => (
                      <ul className="divide-y">
                        {data.items.map((rec) => (
                          <li
                            key={rec.id}
                            className="flex items-start justify-between gap-4 px-5 py-3 text-sm"
                          >
                            <span className="min-w-0">{rec.title}</span>
                            <span className="shrink-0 font-medium tabular-nums">
                              {formatUsd(rec.estimated_savings_monthly, true)}/mo
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </QueryView>
                </Panel>
                <Panel
                  title="Active alerts"
                  actions={<ViewAll href={ROUTES.alerts} label="View all alerts" />}
                  flush
                >
                  <QueryView
                    query={alerts}
                    isEmpty={(data) => data.items.length === 0}
                    empty={<EmptyState title="No active alerts" className="py-8" />}
                  >
                    {(data) => (
                      <ul className="divide-y">
                        {data.items.map((alert) => (
                          <li key={alert.id} className="px-5 py-3 text-sm">
                            <div className="flex items-center justify-between gap-3">
                              <SeverityBadge severity={alert.severity} />
                              <span className="text-xs text-muted-foreground">
                                {formatRelative(alert.triggered_at)}
                              </span>
                            </div>
                            <p className="mt-1">{alert.message}</p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </QueryView>
                </Panel>
                <Panel
                  title="Top services"
                  actions={<ViewAll href={ROUTES.costs} label="View all services" />}
                >
                  <QueryView
                    query={services}
                    isEmpty={(data) => data.length === 0}
                    empty={
                      <p className="text-sm text-muted-foreground">No spend this month yet.</p>
                    }
                  >
                    {(data) => (
                      <BarList
                        items={data.slice(0, 6).map((row) => ({
                          key: `${row.provider}:${row.service}`,
                          label: row.service,
                          value: row.total,
                          color: getProviderColor(row.provider),
                        }))}
                      />
                    )}
                  </QueryView>
                </Panel>
                <Panel
                  title="Connections"
                  actions={<ViewAll href={ROUTES.accounts} label="View all connections" />}
                  flush
                >
                  <ul className="divide-y">
                    {accountPage.items.slice(0, 6).map((account) => (
                      <li
                        key={account.id}
                        className="flex items-center justify-between gap-3 px-5 py-3"
                      >
                        <div className="min-w-0">
                          <Link
                            href={ROUTES.accountDetail(account.id)}
                            className="block truncate text-sm font-medium hover:underline"
                          >
                            {account.name}
                          </Link>
                          <ProviderBadge
                            provider={account.provider}
                            className="text-xs text-muted-foreground"
                          />
                        </div>
                        <div className="shrink-0 text-right">
                          <SyncBadge status={account.last_sync_status} />
                          <p className="text-xs text-muted-foreground">
                            {account.last_sync_at ? formatRelative(account.last_sync_at) : null}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </Panel>
              </div>
            </>
          )}
        </QueryView>
        {accounts.isLoading ? <LoadingSkeleton variant="chart" /> : null}
      </div>
    </>
  );
}
