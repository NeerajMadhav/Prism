/** PRISM FinOps — unit costs: what one order, user or request costs. */

'use client';

import { Calculator, Plus } from 'lucide-react';
import { useState } from 'react';

import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { DataFreshness } from '@/components/common/DataFreshness';
import { EmptyState } from '@/components/common/EmptyState';
import { MonthPicker } from '@/components/common/MonthPicker';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { MetricDialog, MetricValuesDialog } from '@/components/costs/MetricDialogs';
import { Button } from '@/components/ui/button';
import { useCostSummary } from '@/lib/hooks/useCosts';
import { useRemoveMetric, useUnitCosts } from '@/lib/hooks/useMetrics';
import { useOrg } from '@/lib/hooks/useOrg';
import { useMonth } from '@/lib/store/uiStore';
import { formatUsd } from '@/lib/utils/currency';
import { currentMonth } from '@/lib/utils/dates';
import type { UnitCost } from '@/types/metrics';

/** Unit costs are often fractions of a cent, which two decimals would show as zero. */
function formatUnitCost(value: number): string {
  return value >= 1 || value === 0
    ? formatUsd(value)
    : `$${value.toLocaleString('en-US', { maximumSignificantDigits: 3 })}`;
}

export default function UnitCostsPage() {
  const orgId = useOrg()?.id ?? '';
  const [month, setMonth] = useMonth();
  const costs = useUnitCosts(orgId, month);
  const freshness = useCostSummary(orgId, { start: `${month}-01` }).data?.freshness;
  const remove = useRemoveMetric(orgId);
  const [editing, setEditing] = useState<UnitCost | 'new' | null>(null);
  const [entering, setEntering] = useState<UnitCost | null>(null);
  const [deleting, setDeleting] = useState<UnitCost | null>(null);
  const addButton = (
    <RoleGate minRole="admin">
      <Button onClick={() => setEditing('new')}>
        <Plus aria-hidden />
        Add metric
      </Button>
    </RoleGate>
  );

  return (
    <>
      <PageHeader
        title="Unit costs"
        description="What one order, user or request costs you. Shows if spend grows faster than the business."
        actions={costs.data?.length ? addButton : null}
      />
      {costs.data?.length ? <DataFreshness rows={freshness} className="-mt-3 mb-4" /> : null}
      <QueryView
        query={costs}
        skeleton="kpi-row"
        isEmpty={(data) => data.length === 0}
        empty={
          <Panel>
            <EmptyState
              icon={Calculator}
              title="No metrics yet"
              message="Add what your spend pays for, such as orders, then enter how many there were."
              action={addButton}
            />
          </Panel>
        }
      >
        {(data) => (
          <div className="space-y-4">
            <MonthPicker value={month} onChange={setMonth} />
            <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {data.map((metric) => (
                <li key={metric.metric_id} className="flex flex-col rounded-xl border bg-card p-5">
                  <h2 className="truncate font-semibold">{metric.metric_name}</h2>
                  <p className="mt-3 text-2xl font-semibold tabular-nums">
                    {metric.cost_per_unit === null ? '–' : formatUnitCost(metric.cost_per_unit)}
                    <span className="text-sm font-normal text-muted-foreground">
                      {' '}
                      per {metric.unit}
                    </span>
                  </p>
                  <p className="mt-1 mb-4 text-sm text-muted-foreground">
                    {metric.cost_per_unit === null
                      ? 'No numbers entered for this month.'
                      : `${formatUsd(metric.cloud_total)} spend ÷ ${metric.metric_total.toLocaleString()}`}
                  </p>
                  <RoleGate minRole="editor">
                    <div className="mt-auto flex flex-wrap gap-2 border-t pt-4">
                      <Button size="sm" variant="outline" onClick={() => setEntering(metric)}>
                        Enter numbers
                      </Button>
                      <RoleGate minRole="admin">
                        <Button size="sm" variant="outline" onClick={() => setEditing(metric)}>
                          Edit
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setDeleting(metric)}>
                          Delete
                        </Button>
                      </RoleGate>
                    </div>
                  </RoleGate>
                </li>
              ))}
            </ul>
          </div>
        )}
      </QueryView>
      {editing ? (
        <MetricDialog
          orgId={orgId}
          metric={editing === 'new' ? undefined : editing}
          onClose={() => setEditing(null)}
        />
      ) : null}
      {entering ? (
        <MetricValuesDialog
          orgId={orgId}
          metric={entering}
          defaultDate={
            month === currentMonth() ? new Date().toISOString().slice(0, 10) : `${month}-01`
          }
          onClose={() => setEntering(null)}
        />
      ) : null}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => (open ? undefined : setDeleting(null))}
        title={`Delete ${deleting?.metric_name}?`}
        description="It disappears here and in reports. Adding the same name again brings its numbers back."
        confirmLabel="Delete"
        destructive
        loading={remove.isPending}
        onConfirm={() => {
          if (deleting) remove.mutate(deleting.metric_id, { onSuccess: () => setDeleting(null) });
        }}
      />
    </>
  );
}
