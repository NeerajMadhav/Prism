/** PRISM FinOps — cost explorer for one billing month. */

'use client';

import { Download } from 'lucide-react';
import { useState } from 'react';

import { BarList } from '@/components/charts/BarList';
import { DailySpendChart } from '@/components/charts/DailySpendChart';
import { DataCard } from '@/components/common/DataCard';
import { DataFreshness } from '@/components/common/DataFreshness';
import { DeltaBadge } from '@/components/common/DeltaBadge';
import { EmptyState } from '@/components/common/EmptyState';
import { MonthPicker } from '@/components/common/MonthPicker';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import { SelectMenu, type SelectOption } from '@/components/common/SelectMenu';
import { Button } from '@/components/ui/button';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useAccounts } from '@/lib/hooks/useAccounts';
import {
  useCostsByAccount,
  useCostsByDay,
  useCostsByService,
  useCostSummary,
  useExportCosts,
} from '@/lib/hooks/useCosts';
import { useOrg } from '@/lib/hooks/useOrg';
import { useMonth, useUiStore } from '@/lib/store/uiStore';
import { formatUsd } from '@/lib/utils/currency';
import { currentMonth, formatDay, formatMonth } from '@/lib/utils/dates';
import { ALL_PROVIDERS, getProviderColor, getProviderLabel } from '@/lib/utils/providers';
import type { Provider } from '@/types/api';
import type { CostView } from '@/types/costs';

const VIEW_OPTIONS: SelectOption<CostView>[] = [
  { value: 'unblended', label: 'As billed' },
  { value: 'amortized', label: 'Amortized' },
];
export default function CostsPage() {
  const orgId = useOrg()?.id ?? '';
  const view = useUiStore((s) => s.costView);
  const setView = useUiStore((s) => s.setCostView);
  const [month, setMonth] = useMonth();
  const [provider, setProvider] = useState<Provider | 'all'>('all');

  const [accountId, setAccountId] = useState('all');
  const accounts = useAccounts(orgId).data?.items ?? [];
  const choices = accounts.filter((a) => provider === 'all' || a.provider === provider);

  const params = {
    start: `${month}-01`,
    view,
    provider: provider === 'all' ? undefined : provider,
    account_id: accountId === 'all' ? undefined : accountId,
  };
  const summary = useCostSummary(orgId, params);
  const services = useCostsByService(orgId, params);
  const byDay = useCostsByDay(orgId, params);
  const byAccount = useCostsByAccount(orgId, params);
  const exportCosts = useExportCosts(orgId);

  const rows = services.data ?? [];
  const days = byDay.data ?? [];
  const total = summary.data?.total;
  const spendDays = days.filter((day) => day.total !== 0);
  // Days still filling up would pull the average down.
  const fullDays = spendDays.filter((day) => day.pending.length === 0);
  const peak = spendDays.reduce<(typeof days)[number] | null>(
    (max, day) => (max === null || day.total > max.total ? day : max),
    null,
  );

  return (
    <>
      <PageHeader title="Costs" description="Billing days are UTC. Amounts are in US dollars." />
      <div className="mb-6 flex flex-wrap items-center gap-2">
        <MonthPicker value={month} onChange={setMonth} />
        <SelectMenu
          label="Provider"
          value={provider}
          options={[
            { value: 'all', label: 'All providers' },
            ...ALL_PROVIDERS.filter((p) => accounts.some((a) => a.provider === p)).map((p) => ({
              value: p,
              label: getProviderLabel(p),
            })),
          ]}
          onChange={(next) => {
            setProvider(next);
            setAccountId('all');
          }}
        />
        {accounts.length > 1 ? (
          <SelectMenu
            label="Account"
            value={accountId}
            options={[
              { value: 'all', label: 'All accounts' },
              ...choices.map((a) => ({ value: a.id, label: a.name })),
            ]}
            onChange={setAccountId}
          />
        ) : null}
        <SelectMenu label="Cost type" value={view} options={VIEW_OPTIONS} onChange={setView} />
      </div>
      <DataFreshness rows={summary.data?.freshness} className="-mt-3 mb-4" />
      <div className="space-y-6">
        <div className="grid gap-4 sm:grid-cols-3">
          <DataCard
            title={formatMonth(month)}
            value={total === undefined ? '–' : formatUsd(total)}
            subtitle={
              summary.data?.mom_pct != null ? (
                <span className="flex items-center gap-1.5">
                  <DeltaBadge pct={summary.data.mom_pct} />
                  {month === currentMonth() ? 'vs same days last month' : 'vs the month before'}
                </span>
              ) : null
            }
          />
          <DataCard
            title="Average per day"
            value={
              fullDays.length > 0
                ? formatUsd(fullDays.reduce((sum, day) => sum + day.total, 0) / fullDays.length)
                : '–'
            }
            subtitle={`Over ${fullDays.length} complete ${fullDays.length === 1 ? 'day' : 'days'}`}
          />
          <DataCard
            title="Highest day"
            value={peak ? formatUsd(peak.total) : '–'}
            subtitle={peak ? formatDay(peak.date, 'EEEE, MMM d') : 'No spend'}
          />
        </div>
        <QueryView query={byDay} skeleton="chart">
          {(data) => <DailySpendChart days={data} />}
        </QueryView>
        {(byAccount.data?.length ?? 0) > 1 ? (
          <Panel title="Accounts">
            <BarList
              share
              items={(byAccount.data ?? []).map((row) => ({
                key: row.account_id,
                label: row.is_active ? row.name : `${row.name} (disconnected)`,
                value: row.total,
                color: getProviderColor(row.provider),
              }))}
            />
          </Panel>
        ) : null}
        <Panel
          title="Services"
          description={
            month === currentMonth()
              ? 'Change compares complete days with the same days last month.'
              : 'Change compares with the month before.'
          }
          actions={
            <Button
              variant="outline"
              size="sm"
              disabled={rows.length === 0 || exportCosts.isPending}
              title="Every daily cost line, in the FinOps FOCUS format"
              onClick={() => exportCosts.mutate(params)}
            >
              <Download aria-hidden />
              {exportCosts.isPending ? 'Preparing…' : 'Export CSV'}
            </Button>
          }
          flush
        >
          <QueryView
            query={services}
            skeleton="table"
            isEmpty={() => rows.length === 0}
            empty={
              <EmptyState
                title={`No spend in ${formatMonth(month)}`}
                message="Pick another month, or check that your cloud accounts are syncing."
              />
            }
          >
            {() => (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-5">Service</TableHead>
                    <TableHead className="hidden sm:table-cell">Provider</TableHead>
                    <TableHead className="text-right">Change</TableHead>
                    <TableHead className="pr-5 text-right">Cost</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => (
                    <TableRow key={`${row.provider}:${row.service}`}>
                      <TableCell
                        className="max-w-36 truncate pl-5 font-medium sm:max-w-80"
                        title={row.service}
                      >
                        {row.service}
                      </TableCell>
                      <TableCell className="hidden sm:table-cell">
                        <ProviderBadge provider={row.provider} />
                      </TableCell>
                      <TableCell className="text-right">
                        <DeltaBadge pct={row.mom_pct} unknown={!row.has_complete_days} />
                      </TableCell>
                      <TableCell className="pr-5 text-right font-medium tabular-nums">
                        {formatUsd(row.total)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </QueryView>
        </Panel>
      </div>
    </>
  );
}
