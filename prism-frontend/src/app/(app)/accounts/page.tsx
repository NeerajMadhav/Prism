/** PRISM FinOps — connections: where costs come from, their sync state, and adding more. */

'use client';

import { Cloud, Plus } from 'lucide-react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';

import { AccountActions } from '@/components/accounts/AccountActions';
import { ConnectionDialog } from '@/components/accounts/ConnectionDialog';
import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { SelectMenu } from '@/components/common/SelectMenu';
import { SyncBadge } from '@/components/common/SyncBadge';
import { Button } from '@/components/ui/button';
import { ROUTES } from '@/lib/constants/routes';
import { useAccounts, useSyncAll } from '@/lib/hooks/useAccounts';
import { useCostsByAccount } from '@/lib/hooks/useCosts';
import { useOrg } from '@/lib/hooks/useOrg';
import { formatUsd } from '@/lib/utils/currency';
import { formatDay, formatRelative } from '@/lib/utils/dates';
import { ALL_PROVIDERS, getProviderLabel } from '@/lib/utils/providers';
import type { Provider } from '@/types/api';

const STATE_OPTIONS = [
  { value: 'all', label: 'Any status' },
  { value: 'failed', label: 'Needs attention' },
] as const;

function Connections() {
  const orgId = useOrg()?.id ?? '';
  const router = useRouter();
  // In the address, so the checklist and the search box can open the form directly.
  const adding = useSearchParams().has('add');
  const accounts = useAccounts(orgId);
  const spend = useCostsByAccount(orgId);
  const syncAll = useSyncAll(orgId);
  const [provider, setProvider] = useState<Provider | 'all'>('all');
  const [state, setState] = useState<'all' | 'failed'>('all');

  const items = accounts.data?.items ?? [];
  const providers = ALL_PROVIDERS.filter((p) => items.some((a) => a.provider === p));
  const shown = items
    .filter((a) => provider === 'all' || a.provider === provider)
    .filter((a) => state === 'all' || a.last_sync_status === 'failed')
    .toSorted((a, b) => a.provider.localeCompare(b.provider) || a.name.localeCompare(b.name));
  const spendOf = new Map(spend.data?.map((row) => [row.account_id, row.total]));
  const addButton = (
    <RoleGate minRole="admin">
      <Button render={<Link href={ROUTES.accountsConnect} scroll={false} />}>
        <Plus aria-hidden />
        Add connection
      </Button>
    </RoleGate>
  );

  return (
    <>
      <PageHeader
        title="Connections"
        description="Where PRISM reads costs from. Add as many as you like; they sync by themselves several times a day."
        actions={
          items.length > 0 ? (
            <>
              {items.length > 1 ? (
                <RoleGate minRole="admin">
                  <Button
                    variant="outline"
                    disabled={syncAll.isPending}
                    onClick={() => syncAll.mutate()}
                  >
                    Sync all
                  </Button>
                </RoleGate>
              ) : null}
              {addButton}
            </>
          ) : null
        }
      />
      {items.length > 5 ? (
        <div className="mb-4 flex flex-wrap gap-2">
          <SelectMenu
            label="Provider"
            value={provider}
            options={[
              { value: 'all', label: `All providers (${items.length})` },
              ...providers.map((p) => ({
                value: p,
                label: `${getProviderLabel(p)} (${items.filter((a) => a.provider === p).length})`,
              })),
            ]}
            onChange={setProvider}
          />
          <SelectMenu
            label="Status"
            value={state}
            options={[...STATE_OPTIONS]}
            onChange={setState}
          />
        </div>
      ) : null}
      <QueryView
        query={accounts}
        skeleton="kpi-row"
        isEmpty={() => shown.length === 0}
        empty={
          <Panel>
            {items.length > 0 ? (
              <EmptyState title="No connection matches" message="Change the filters above." />
            ) : (
              <EmptyState
                icon={Cloud}
                title="No connections yet"
                message="Add your cloud, data platform or AI provider to see what you spend."
                action={addButton}
              />
            )}
          </Panel>
        }
      >
        {() => (
          <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {shown.map((account) => (
              <li key={account.id} className="flex min-w-0 flex-col rounded-xl border bg-card p-5">
                <div className="flex items-center justify-between gap-2">
                  <ProviderBadge provider={account.provider} />
                  <SyncBadge status={account.last_sync_status} />
                </div>
                <h2 className="mt-3 truncate font-semibold">
                  <Link href={ROUTES.accountDetail(account.id)} className="hover:underline">
                    {account.name}
                  </Link>
                </h2>
                <p
                  className="truncate text-sm text-muted-foreground"
                  title={account.provider_account_id}
                >
                  {account.provider_account_id}
                </p>
                <p className="mt-4 text-sm text-muted-foreground">
                  <span className="text-lg font-semibold text-foreground tabular-nums">
                    {spend.data ? formatUsd(spendOf.get(account.id) ?? 0) : '–'}
                  </span>{' '}
                  this month
                </p>
                <p className="mt-1 mb-4 line-clamp-2 text-sm text-muted-foreground">
                  {account.last_sync_status === 'failed' && account.error_message
                    ? account.error_message
                    : account.last_sync_at
                      ? `Synced ${formatRelative(account.last_sync_at)}${
                          account.complete_through
                            ? `. Costs complete up to ${formatDay(account.complete_through)}.`
                            : ''
                        }`
                      : 'Not synced yet'}
                </p>
                <RoleGate minRole="admin">
                  <div className="mt-auto border-t pt-4">
                    <AccountActions orgId={orgId} account={account} />
                  </div>
                </RoleGate>
              </li>
            ))}
          </ul>
        )}
      </QueryView>
      {adding ? (
        <RoleGate minRole="admin">
          <ConnectionDialog
            orgId={orgId}
            onClose={() => router.replace(ROUTES.accounts, { scroll: false })}
          />
        </RoleGate>
      ) : null}
    </>
  );
}

export default function ConnectionsPage() {
  return (
    <Suspense>
      <Connections />
    </Suspense>
  );
}
