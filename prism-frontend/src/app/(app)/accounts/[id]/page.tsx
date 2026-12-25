/** PRISM FinOps — one connection: state, sync history, actions. */

'use client';

import { ArrowLeft } from 'lucide-react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';

import { AccountActions } from '@/components/accounts/AccountActions';
import { DataCard } from '@/components/common/DataCard';
import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { SyncBadge } from '@/components/common/SyncBadge';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { ROUTES } from '@/lib/constants/routes';
import { useAccount, useSyncLogs } from '@/lib/hooks/useAccounts';
import { useOrg } from '@/lib/hooks/useOrg';
import { formatDate, formatDay, formatRelative } from '@/lib/utils/dates';

export default function AccountDetailPage() {
  const { id } = useParams<{ id: string }>();
  const org = useOrg();
  const orgId = org?.id ?? '';
  const account = useAccount(orgId, id);
  const logs = useSyncLogs(orgId, id);
  const router = useRouter();

  return (
    <>
      <Link
        href={ROUTES.accounts}
        className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden />
        Connections
      </Link>
      <QueryView query={account} skeleton="kpi-row">
        {(data) => (
          <>
            <PageHeader
              title={data.name}
              description={
                <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <ProviderBadge provider={data.provider} />
                  <span className="break-all">{data.provider_account_id}</span>
                </span>
              }
              actions={
                <RoleGate minRole="admin">
                  <AccountActions
                    orgId={orgId}
                    account={data}
                    onDeleted={() => router.replace(ROUTES.accounts)}
                  />
                </RoleGate>
              }
            />
            <div className="space-y-6">
              {data.last_sync_status === 'failed' ? (
                <Alert variant="destructive">
                  <AlertTitle>The last sync failed</AlertTitle>
                  <AlertDescription>{data.error_message}</AlertDescription>
                </Alert>
              ) : null}
              <div className="grid gap-4 sm:grid-cols-3">
                <DataCard
                  title="Sync"
                  value={<SyncBadge status={data.last_sync_status} />}
                  subtitle={data.last_sync_at ? formatRelative(data.last_sync_at) : null}
                />
                <DataCard
                  title="Costs complete up to"
                  value={
                    data.complete_through ? formatDay(data.complete_through, 'MMM d, yyyy') : '–'
                  }
                  subtitle={data.delay}
                />
                <DataCard
                  title="Records in the last sync"
                  value={data.records_synced.toLocaleString()}
                />
              </div>
              <Panel title="Sync history" flush>
                <QueryView
                  query={logs}
                  skeleton="table"
                  isEmpty={(page) => page.items.length === 0}
                  empty={<EmptyState title="No syncs yet" className="py-8" />}
                >
                  {(page) => (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead className="pl-5">Started</TableHead>
                          <TableHead>Result</TableHead>
                          <TableHead className="pr-5 text-right">Records</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {page.items.map((log) => (
                          <TableRow key={log.id}>
                            <TableCell className="pl-5">
                              {formatDate(log.started_at, org?.timezone ?? 'UTC', 'MMM d, HH:mm')}
                            </TableCell>
                            <TableCell className="whitespace-normal">
                              <SyncBadge status={log.status} />
                              {log.error_message ? (
                                <span className="block max-w-xl text-xs text-muted-foreground">
                                  {log.error_message}
                                </span>
                              ) : null}
                            </TableCell>
                            <TableCell className="pr-5 text-right tabular-nums">
                              {log.records_synced?.toLocaleString() ?? '–'}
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
        )}
      </QueryView>
    </>
  );
}
