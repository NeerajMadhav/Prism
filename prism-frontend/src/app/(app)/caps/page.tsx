/** PRISM FinOps — monthly budgets and how much of each is used. */

'use client';

import { Plus, Wallet } from 'lucide-react';
import { useState } from 'react';

import { BudgetDialog } from '@/components/caps/BudgetDialog';
import { BudgetMeter } from '@/components/charts/BudgetMeter';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { Button } from '@/components/ui/button';
import { useAccounts } from '@/lib/hooks/useAccounts';
import { useCaps, useRemoveCap } from '@/lib/hooks/useCaps';
import { useOrg } from '@/lib/hooks/useOrg';
import { formatUsd } from '@/lib/utils/currency';
import { getProviderLabel } from '@/lib/utils/providers';
import type { BudgetCap } from '@/types/caps';

export default function BudgetsPage() {
  const orgId = useOrg()?.id ?? '';
  const caps = useCaps(orgId);
  const accounts = useAccounts(orgId).data?.items ?? [];
  const remove = useRemoveCap(orgId);
  const [editing, setEditing] = useState<BudgetCap | 'new' | null>(null);
  const [removing, setRemoving] = useState<BudgetCap | null>(null);

  function covers(cap: BudgetCap): string {
    if (cap.scope === 'platform') return getProviderLabel(cap.provider ?? '');
    if (cap.scope === 'service') return cap.service ?? '';
    return accounts.find((a) => a.id === cap.account_id)?.name ?? 'Disconnected account';
  }
  const newButton = (
    <RoleGate minRole="editor">
      <Button onClick={() => setEditing('new')}>
        <Plus aria-hidden />
        New budget
      </Button>
    </RoleGate>
  );

  return (
    <>
      <PageHeader
        title="Budgets"
        description="A monthly limit per provider, account or service, with alerts before it is reached."
        actions={caps.data?.items.length ? newButton : null}
      />
      <QueryView
        query={caps}
        skeleton="table"
        isEmpty={(data) => data.items.length === 0}
        empty={
          <Panel>
            <EmptyState
              icon={Wallet}
              title="No budgets yet"
              message="Set one to be warned before spend gets out of hand."
              action={newButton}
            />
          </Panel>
        }
      >
        {(data) => (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {data.items.map((cap) => (
              <article key={cap.id} className="flex flex-col rounded-xl border bg-card p-5">
                <h2 className="truncate font-semibold">{cap.name}</h2>
                <p className="truncate text-sm text-muted-foreground">{covers(cap)}</p>
                <p className="mt-4 mb-2 flex items-baseline justify-between gap-2 text-sm">
                  <span>
                    <span className="text-lg font-semibold">{formatUsd(cap.current_spend)}</span>{' '}
                    <span className="text-muted-foreground">of {formatUsd(cap.amount)}</span>
                  </span>
                  <span className="font-medium tabular-nums">{Math.round(cap.pct_used)}%</span>
                </p>
                <BudgetMeter pct={cap.pct_used} label={`${cap.name} budget used`} />
                <p className="mt-2 text-sm text-muted-foreground">
                  {cap.pct_used >= 100
                    ? `Over by ${formatUsd(cap.current_spend - cap.amount)}`
                    : `${formatUsd(cap.amount - cap.current_spend)} left this month`}
                </p>
                <RoleGate minRole="editor">
                  <div className="mt-4 flex gap-2 border-t pt-4">
                    <Button size="sm" variant="outline" onClick={() => setEditing(cap)}>
                      Edit
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setRemoving(cap)}>
                      Delete
                    </Button>
                  </div>
                </RoleGate>
              </article>
            ))}
          </div>
        )}
      </QueryView>
      {editing ? (
        <BudgetDialog
          orgId={orgId}
          cap={editing === 'new' ? undefined : editing}
          onClose={() => setEditing(null)}
        />
      ) : null}
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => (open ? undefined : setRemoving(null))}
        title={`Delete ${removing?.name}?`}
        description="Its alerts stop. Past alerts and costs are kept."
        confirmLabel="Delete budget"
        destructive
        loading={remove.isPending}
        onConfirm={() => {
          if (removing) remove.mutate(removing.id, { onSuccess: () => setRemoving(null) });
        }}
      />
    </>
  );
}
