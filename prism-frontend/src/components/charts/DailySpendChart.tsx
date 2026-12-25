/**
 * PRISM FinOps — daily spend, stacked by provider, with a table view of the same numbers.
 *
 * Colors belong to the provider (globals.css) and were checked for color-blind separation in the
 * stacking order of ALL_PROVIDERS. The table is the accessible equivalent of the bars.
 */

'use client';

import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

import { ProviderBadge } from '@/components/common/ProviderBadge';
import { Panel } from '@/components/common/Panel';
import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { formatUsd } from '@/lib/utils/currency';
import { formatDay } from '@/lib/utils/dates';
import { ALL_PROVIDERS, getProviderColor } from '@/lib/utils/providers';
import type { Provider } from '@/types/api';
import type { CostByDay } from '@/types/costs';

const TICK = { fill: 'var(--muted-foreground)', fontSize: 12 };

/** A missing amount on an open day is not zero spend: the provider has not sent it yet. */
function dayAmount(day: CostByDay, provider: Provider): string {
  const amount = day.by_provider[provider];
  if (amount === undefined && day.pending.includes(provider)) return 'Not in yet';
  return formatUsd(amount ?? 0);
}

interface DayTooltipProps {
  active?: boolean;
  payload?: readonly { payload?: CostByDay }[];
  providers: Provider[];
}

function DayTooltip({ active, payload, providers }: DayTooltipProps) {
  const day = payload?.[0]?.payload;
  if (!active || !day) return null;
  return (
    <div className="min-w-44 rounded-lg border bg-popover p-3 text-sm shadow-md">
      <p className="mb-1.5 font-medium">{formatDay(day.date, 'EEE, MMM d')}</p>
      {providers.map((provider) => (
        <p key={provider} className="flex justify-between gap-4">
          <ProviderBadge provider={provider} />
          <span className="tabular-nums">{dayAmount(day, provider)}</span>
        </p>
      ))}
      {providers.length > 1 ? (
        <p className="mt-1.5 flex justify-between gap-4 border-t pt-1.5 font-medium">
          Total <span className="tabular-nums">{formatUsd(day.total)}</span>
        </p>
      ) : null}
      {day.pending.length > 0 ? (
        <p className="mt-1.5 text-xs text-muted-foreground">Costs for this day can still rise.</p>
      ) : null}
    </div>
  );
}

export function DailySpendChart({ days }: { days: CostByDay[] }) {
  const [asTable, setAsTable] = useState(false);
  const providers = useMemo(
    () => ALL_PROVIDERS.filter((p) => days.some((day) => (day.by_provider[p] ?? 0) !== 0)),
    [days],
  );
  const unfinished = days.some((day) => day.pending.length > 0);

  return (
    <Panel
      title="Daily spend"
      description={unfinished ? 'Paler bars are not complete yet and can still rise.' : undefined}
      actions={
        <Button variant="outline" size="sm" onClick={() => setAsTable(!asTable)}>
          {asTable ? 'Show chart' : 'Show table'}
        </Button>
      }
    >
      {providers.length > 1 ? (
        <div className="mb-3 flex flex-wrap gap-x-4 gap-y-1">
          {providers.map((provider) => (
            <ProviderBadge key={provider} provider={provider} />
          ))}
        </div>
      ) : null}
      {asTable ? (
        <div className="max-h-80 overflow-y-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Day (UTC)</TableHead>
                {providers.map((provider) => (
                  <TableHead key={provider} className="text-right">
                    <ProviderBadge provider={provider} />
                  </TableHead>
                ))}
                <TableHead className="text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {days.toReversed().map((day) => (
                <TableRow key={day.date}>
                  <TableCell>{formatDay(day.date)}</TableCell>
                  {providers.map((provider) => (
                    <TableCell key={provider} className="text-right tabular-nums">
                      {dayAmount(day, provider)}
                    </TableCell>
                  ))}
                  <TableCell className="text-right font-medium tabular-nums">
                    {formatUsd(day.total)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      ) : (
        <div className="h-64" role="img" aria-label="Daily spend chart. Use Show table for the numbers.">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={days} stackOffset="sign" margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--border)" />
              <XAxis
                dataKey="date"
                tickFormatter={(day: string) => formatDay(day)}
                tick={TICK}
                tickLine={false}
                axisLine={{ stroke: 'var(--input)' }}
                minTickGap={28}
              />
              <YAxis
                tickFormatter={(value: number) => formatUsd(value, true).replace('.00', '')}
                tick={TICK}
                tickLine={false}
                axisLine={false}
                width={56}
              />
              <Tooltip
                cursor={{ fill: 'var(--muted)' }}
                content={({ active, payload }) => (
                  <DayTooltip active={active} payload={payload} providers={providers} />
                )}
              />
              {providers.map((provider, index) => (
                <Bar
                  key={provider}
                  stackId="spend"
                  dataKey={(day: CostByDay) => day.by_provider[provider] ?? 0}
                  fill={getProviderColor(provider)}
                  // A card-colored outline leaves a gap between stacked segments.
                  stroke="var(--card)"
                  strokeWidth={1}
                  maxBarSize={24}
                  radius={index === providers.length - 1 ? [4, 4, 0, 0] : 0}
                  isAnimationActive={false}
                >
                  {days.map((day) => (
                    <Cell
                      key={day.date}
                      fillOpacity={day.pending.includes(provider) ? 0.4 : 1}
                    />
                  ))}
                </Bar>
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  );
}
