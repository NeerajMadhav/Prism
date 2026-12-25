/** PRISM FinOps — projected month-end spend per provider. */

'use client';

import { LineChart } from 'lucide-react';

import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useForecastHistory, useForecasts } from '@/lib/hooks/useForecasts';
import { useOrg } from '@/lib/hooks/useOrg';
import { formatUsd } from '@/lib/utils/currency';
import { currentMonth, formatMonth } from '@/lib/utils/dates';

export default function ForecastsPage() {
  const orgId = useOrg()?.id ?? '';
  const forecasts = useForecasts(orgId);
  const past = (useForecastHistory(orgId).data ?? []).filter((row) => row.actual !== undefined);

  return (
    <>
      <PageHeader
        title="Forecast"
        description="The complete days so far, plus their average for the rest of the month. Updated after every sync."
      />
      <div className="space-y-6">
        <Panel title={`${formatMonth(currentMonth())} at month end`} flush>
          <QueryView
            query={forecasts}
            skeleton="table"
            isEmpty={(data) => data.length === 0}
            empty={
              <EmptyState
                icon={LineChart}
                title="No forecast yet"
                message="It appears after a few complete days of spend this month."
              />
            }
          >
            {(data) => (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-5">Provider</TableHead>
                    <TableHead className="hidden text-right sm:table-cell">
                      Average per day
                    </TableHead>
                    <TableHead className="text-right">Budget</TableHead>
                    <TableHead className="pr-5 text-right">Forecast</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.map((row) => (
                    <TableRow key={row.provider}>
                      <TableCell className="pl-5">
                        <ProviderBadge provider={row.provider} />
                      </TableCell>
                      <TableCell className="hidden text-right tabular-nums sm:table-cell">
                        {formatUsd(row.daily_avg)}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {row.cap_amount ? formatUsd(row.cap_amount) : 'None'}
                      </TableCell>
                      <TableCell className="pr-5 text-right">
                        <span className="font-medium tabular-nums">
                          {formatUsd(row.projected_total)}
                        </span>
                        {row.will_breach ? (
                          <span className="block text-xs font-medium text-danger">Over budget</span>
                        ) : null}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </QueryView>
        </Panel>
        {past.length > 0 ? (
          <Panel title="Past accuracy" description="How close the forecast was to the bill." flush>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-5">Month</TableHead>
                  <TableHead>Provider</TableHead>
                  <TableHead className="hidden text-right sm:table-cell">Forecast</TableHead>
                  <TableHead className="text-right">Actual</TableHead>
                  <TableHead className="pr-5 text-right">
                    <span className="sm:hidden">Off by</span>
                    <span className="hidden sm:inline">Difference</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {past.map((row) => (
                  <TableRow key={`${row.month}:${row.provider}`}>
                    <TableCell className="pl-5">{formatMonth(row.month.slice(0, 7))}</TableCell>
                    <TableCell>
                      <ProviderBadge provider={row.provider} />
                    </TableCell>
                    <TableCell className="hidden text-right tabular-nums sm:table-cell">
                      {formatUsd(row.projected)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {formatUsd(row.actual ?? 0)}
                    </TableCell>
                    <TableCell className="pr-5 text-right tabular-nums">
                      {row.variance_pct === undefined ? '–' : `${row.variance_pct.toFixed(1)}%`}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Panel>
        ) : null}
      </div>
    </>
  );
}
