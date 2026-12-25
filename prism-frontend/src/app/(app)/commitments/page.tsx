/** PRISM FinOps — reserved instances and savings plans. */

'use client';

import { PiggyBank } from 'lucide-react';

import { DataCard } from '@/components/common/DataCard';
import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { useCommitments, useCommitmentSummary } from '@/lib/hooks/useCommitments';
import { useOrg } from '@/lib/hooks/useOrg';
import { formatUsd } from '@/lib/utils/currency';
import { formatDay } from '@/lib/utils/dates';

function percent(value: number | null): string {
  return value === null ? '–' : `${Math.round(value)}%`;
}

export default function CommitmentsPage() {
  const orgId = useOrg()?.id ?? '';
  const commitments = useCommitments(orgId);
  const summary = useCommitmentSummary(orgId).data;

  return (
    <>
      <PageHeader
        title="Commitments"
        description="Reserved instances and savings plans read from AWS once a day."
      />
      <QueryView
        query={commitments}
        skeleton="table"
        isEmpty={(data) => data.items.length === 0}
        empty={
          <Panel>
            <EmptyState
              icon={PiggyBank}
              title="No commitments found"
              message="Active AWS reservations and savings plans appear here. Purchase advice is under Recommendations."
            />
          </Panel>
        }
      >
        {(data) => (
          <div className="space-y-6">
            <div className="grid gap-4 sm:grid-cols-2">
              <DataCard
                title="Committed per month"
                value={summary ? formatUsd(summary.total_monthly_cost) : '–'}
              />
              <DataCard
                title="Average use"
                value={summary ? percent(summary.avg_utilization_pct) : '–'}
                subtitle="Below 80% means you pay for capacity you do not use"
              />
            </div>
            <Panel flush>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-5">Commitment</TableHead>
                    <TableHead className="hidden sm:table-cell">Provider</TableHead>
                    <TableHead className="text-right">Used</TableHead>
                    <TableHead className="text-right">Ends</TableHead>
                    <TableHead className="hidden pr-5 text-right sm:table-cell">Per month</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.items.map((item) => (
                    <TableRow key={item.id}>
                      <TableCell className="pl-5">
                        <span className="font-medium">
                          {item.commitment_type.replaceAll('_', ' ')}
                        </span>
                        <span className="block text-xs text-muted-foreground">
                          {item.resource_type}
                        </span>
                      </TableCell>
                      <TableCell className="hidden sm:table-cell">
                        <ProviderBadge provider={item.provider} />
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {percent(item.utilization_pct)}
                      </TableCell>
                      <TableCell className="text-right">
                        {item.end_date ? formatDay(item.end_date, 'MMM d, yyyy') : '–'}
                      </TableCell>
                      <TableCell className="hidden pr-5 text-right font-medium tabular-nums sm:table-cell">
                        {item.monthly_cost === null ? '–' : formatUsd(item.monthly_cost)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Panel>
          </div>
        )}
      </QueryView>
    </>
  );
}
