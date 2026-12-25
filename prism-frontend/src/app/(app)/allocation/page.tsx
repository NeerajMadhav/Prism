/** PRISM FinOps — who the spend belongs to: spend by tag, and the rules that fill the gaps. */

'use client';

import { Plus } from 'lucide-react';
import { useState } from 'react';

import { BarList } from '@/components/charts/BarList';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { DataCard } from '@/components/common/DataCard';
import { EmptyState } from '@/components/common/EmptyState';
import { MonthPicker } from '@/components/common/MonthPicker';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { SelectMenu } from '@/components/common/SelectMenu';
import { editableCondition, FIELD_OPTIONS, RuleDialog } from '@/components/costs/RuleDialog';
import { Button } from '@/components/ui/button';
import { useAccounts } from '@/lib/hooks/useAccounts';
import { useCostsByTag, useTagKeys } from '@/lib/hooks/useCosts';
import { useOrg } from '@/lib/hooks/useOrg';
import { useAllocationRules, useRemoveRule } from '@/lib/hooks/useVirtualTags';
import { useMonth } from '@/lib/store/uiStore';
import { formatUsd } from '@/lib/utils/currency';
import { formatMonth } from '@/lib/utils/dates';
import { getProviderLabel } from '@/lib/utils/providers';
import type { AllocationRule } from '@/types/virtual-tags';

const SHOWN = 12;

function RuleList({ orgId, rules }: { orgId: string; rules: AllocationRule[] }) {
  const accounts = useAccounts(orgId).data?.items ?? [];
  const remove = useRemoveRule(orgId);
  const [removing, setRemoving] = useState<AllocationRule | null>(null);
  const [editing, setEditing] = useState<AllocationRule | null>(null);

  function describe({ field, operator, op, value = '' }: AllocationRule['conditions'][number]) {
    const name = FIELD_OPTIONS.find((o) => o.value === field)?.label ?? field ?? 'Service';
    if (field === 'account_id') {
      return `${name} is ${accounts.find((a) => a.id === value)?.name ?? 'a removed account'}`;
    }
    if (field === 'provider') return `${name} is ${getProviderLabel(value)}`;
    return `${name} ${(operator ?? op ?? '').replaceAll('_', ' ')} “${value}”`;
  }

  return (
    <>
      <ol className="divide-y">
        {rules.map((rule) => (
          <li key={rule.id} className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
            <span className="min-w-0 break-words">
              {rule.conditions.map(describe).join(' and ')}
              <span className="text-muted-foreground"> counts as </span>
              <span className="font-medium">
                {rule.tag_key}: {rule.tag_value}
              </span>
            </span>
            <RoleGate minRole="editor">
              <div className="flex shrink-0 gap-2">
                {editableCondition(rule) ? (
                  <Button
                    size="sm"
                    variant="outline"
                    aria-label={`Edit rule ${rule.name}`}
                    onClick={() => setEditing(rule)}
                  >
                    Edit
                  </Button>
                ) : null}
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Delete rule ${rule.name}`}
                  onClick={() => setRemoving(rule)}
                >
                  Delete
                </Button>
              </div>
            </RoleGate>
          </li>
        ))}
      </ol>
      {editing ? (
        <RuleDialog
          orgId={orgId}
          rule={editing}
          defaultKey={editing.tag_key}
          onClose={() => setEditing(null)}
        />
      ) : null}
      <ConfirmDialog
        open={removing !== null}
        title="Delete this rule?"
        description="Costs it assigned go back to the provider’s own tags."
        confirmLabel="Delete"
        destructive
        loading={remove.isPending}
        onOpenChange={(open) => (open ? undefined : setRemoving(null))}
        onConfirm={() => {
          if (removing) remove.mutate(removing.id, { onSuccess: () => setRemoving(null) });
        }}
      />
    </>
  );
}

export default function AllocationPage() {
  const orgId = useOrg()?.id ?? '';
  const [month, setMonth] = useMonth();
  const [chosenKey, setChosenKey] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const params = { start: `${month}-01` };
  const keys = useTagKeys(orgId, params);
  const available = keys.data ?? [];
  const tagKey =
    chosenKey && available.includes(chosenKey)
      ? chosenKey
      : (available.find((key) => key === 'team') ?? available[0] ?? '');
  const spend = useCostsByTag(orgId, tagKey, params);
  const rules = useAllocationRules(orgId);
  const unassigned = spend.data?.find((row) => row.tag_value === null);
  const named = spend.data?.filter((row) => row.tag_value !== null) ?? [];
  const rest = named.slice(SHOWN).reduce((sum, row) => sum + row.total, 0);
  const addButton = (
    <RoleGate minRole="editor">
      <Button onClick={() => setAdding(true)}>
        <Plus aria-hidden />
        Assign spend
      </Button>
    </RoleGate>
  );

  return (
    <>
      <PageHeader
        title="Allocation"
        description="See which team, product or environment the spend belongs to."
        actions={available.length > 0 ? addButton : null}
      />
      <div className="space-y-6">
        <QueryView
          query={keys}
          isEmpty={(data) => data.length === 0}
          empty={
            <Panel>
              <EmptyState
                title="Nothing to group by yet"
                message="Your costs have no tags this month. Add a rule, for example: everything in this account belongs to the Platform team."
                action={addButton}
              />
            </Panel>
          }
        >
          {(data) => (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <MonthPicker value={month} onChange={setMonth} />
                <SelectMenu
                  label="Group by"
                  value={tagKey}
                  options={data.map((key) => ({ value: key, label: `By ${key}` }))}
                  onChange={setChosenKey}
                />
              </div>
              <div className="grid gap-6 lg:grid-cols-3">
                <Panel
                  title={`Spend by ${tagKey}`}
                  description={formatMonth(month)}
                  className="lg:col-span-2"
                >
                  <QueryView
                    query={spend}
                    isEmpty={(rows) => rows.length === 0}
                    empty={<p className="text-sm text-muted-foreground">No spend this month.</p>}
                  >
                    {() => (
                      <BarList
                        share
                        items={[
                          ...named.slice(0, SHOWN).map((row) => ({
                            key: `value:${row.tag_value}`,
                            label: row.tag_value,
                            value: row.total,
                            color: 'var(--primary)',
                          })),
                          ...(rest > 0
                            ? [
                                {
                                  key: 'rest',
                                  label: `${named.length - SHOWN} more`,
                                  value: rest,
                                  color: 'var(--primary)',
                                },
                              ]
                            : []),
                          ...(unassigned
                            ? [
                                {
                                  key: 'unassigned',
                                  label: 'Not assigned',
                                  value: unassigned.total,
                                  color: 'var(--muted-foreground)',
                                },
                              ]
                            : []),
                        ]}
                      />
                    )}
                  </QueryView>
                </Panel>
                <DataCard
                  className="self-start"
                  title="Assigned"
                  value={spend.data ? `${Math.floor(100 - (unassigned?.pct_of_total ?? 0))}%` : '–'}
                  subtitle={
                    unassigned
                      ? `${formatUsd(unassigned.total)} belongs to nobody yet`
                      : 'All spend has an owner'
                  }
                />
              </div>
            </>
          )}
        </QueryView>
        <Panel title="Rules" description="The first rule that matches wins." flush>
          <QueryView
            query={rules}
            isEmpty={(data) => data.length === 0}
            empty={
              <EmptyState
                title="No rules"
                message="Without rules, only the tags set in your cloud count."
                className="py-8"
              />
            }
          >
            {(data) => <RuleList orgId={orgId} rules={data} />}
          </QueryView>
        </Panel>
      </div>
      {adding ? (
        <RuleDialog orgId={orgId} defaultKey={tagKey || 'team'} onClose={() => setAdding(false)} />
      ) : null}
    </>
  );
}
