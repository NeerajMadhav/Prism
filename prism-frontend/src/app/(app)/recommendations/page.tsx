/** PRISM FinOps — savings recommendations and what was decided about them. */

'use client';

import { Lightbulb, RefreshCw } from 'lucide-react';
import { useState } from 'react';

import { DataCard } from '@/components/common/DataCard';
import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Pagination } from '@/components/common/Pagination';
import { Panel } from '@/components/common/Panel';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { SelectMenu, type SelectOption } from '@/components/common/SelectMenu';
import { Button } from '@/components/ui/button';
import { useOrg } from '@/lib/hooks/useOrg';
import {
  useRecommendations,
  useRefreshRecommendations,
  useUpdateRecommendationStatus,
} from '@/lib/hooks/useRecommendations';
import { formatUsd } from '@/lib/utils/currency';
import { ALL_PROVIDERS, getProviderLabel } from '@/lib/utils/providers';
import type { Provider } from '@/types/api';
import type { RecConfidence, RecStatus } from '@/types/recommendations';

const PAGE_SIZE = 20;
const STATUS_OPTIONS: SelectOption<RecStatus>[] = [
  { value: 'open', label: 'Open' },
  { value: 'implemented', label: 'Done' },
  { value: 'rejected', label: 'Dismissed' },
];
const PROVIDER_OPTIONS: SelectOption<Provider | 'all'>[] = [
  { value: 'all', label: 'All providers' },
  ...ALL_PROVIDERS.map((provider) => ({ value: provider, label: getProviderLabel(provider) })),
];
const TYPE_LABELS: Record<string, string> = {
  idle_resource: 'Unused resource',
  rightsizing: 'Oversized resource',
  commitment: 'Commitment discount',
  cost_spike: 'Unusual increase',
};
const CONFIDENCE_LABELS: Record<RecConfidence, string> = {
  high: 'High confidence',
  medium: 'Medium confidence',
  low: 'Low confidence',
};

export default function RecommendationsPage() {
  const orgId = useOrg()?.id ?? '';
  const [status, setStatus] = useState<RecStatus>('open');
  const [provider, setProvider] = useState<Provider | 'all'>('all');
  const [page, setPage] = useState(1);
  const query = useRecommendations(orgId, {
    status,
    provider: provider === 'all' ? undefined : provider,
    page,
    size: PAGE_SIZE,
  });
  const refresh = useRefreshRecommendations(orgId);
  const update = useUpdateRecommendationStatus(orgId);

  return (
    <>
      <PageHeader
        title="Recommendations"
        description="Advice from your cloud providers plus unused resources and unusual increases found in your data."
        actions={
          <RoleGate minRole="editor">
            <Button variant="outline" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
              <RefreshCw className={refresh.isPending ? 'motion-safe:animate-spin' : ''} aria-hidden />
              Check again
            </Button>
          </RoleGate>
        }
      />
      <div className="space-y-6">
        <DataCard
          title="Possible savings, all open recommendations"
          value={query.data ? `${formatUsd(query.data.open_savings)}/month` : '–'}
          subtitle="Estimates; some overlap, so the real total can be lower."
          className="sm:max-w-md"
        />
        <div className="flex flex-wrap gap-2">
          <SelectMenu
            label="Status"
            value={status}
            options={STATUS_OPTIONS}
            onChange={(next) => {
              setStatus(next);
              setPage(1);
            }}
          />
          <SelectMenu
            label="Provider"
            value={provider}
            options={PROVIDER_OPTIONS}
            onChange={(next) => {
              setProvider(next);
              setPage(1);
            }}
          />
        </div>
        <QueryView
          query={query}
          skeleton="table"
          isEmpty={(data) => data.items.length === 0}
          empty={
            <Panel>
              <EmptyState
                icon={Lightbulb}
                title={status === 'open' ? 'No open recommendations' : 'Nothing here yet'}
                message={
                  status === 'open'
                    ? 'Provider advice is checked once a day, your own data after every sync.'
                    : 'Recommendations you mark as done or dismiss are listed here.'
                }
              />
            </Panel>
          }
        >
          {(data) => (
            <Panel flush>
              <ul className="divide-y">
                {data.items.map((rec) => (
                  <li key={rec.id} className="flex flex-col gap-4 px-5 py-4 sm:flex-row">
                    <div className="min-w-0 flex-1">
                      <h2 className="font-medium">{rec.title}</h2>
                      <p className="mt-1 max-w-prose text-sm text-muted-foreground">
                        {rec.description}
                      </p>
                      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                        {rec.provider ? (
                          <ProviderBadge provider={rec.provider} className="text-xs" />
                        ) : null}
                        {rec.account_name ? <span>{rec.account_name}</span> : null}
                        <span>{TYPE_LABELS[rec.type] ?? rec.type.replaceAll('_', ' ')}</span>
                        <span>{CONFIDENCE_LABELS[rec.confidence]}</span>
                      </div>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 sm:flex-col sm:items-end">
                      <p className="font-semibold tabular-nums">
                        {rec.estimated_savings_monthly > 0
                          ? `${formatUsd(rec.estimated_savings_monthly)}/mo`
                          : 'Review'}
                      </p>
                      {status === 'open' ? (
                        <RoleGate minRole="editor">
                          <div className="flex gap-2">
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={update.isPending}
                              onClick={() =>
                                update.mutate({ recommendationId: rec.id, status: 'rejected' })
                              }
                            >
                              Dismiss
                            </Button>
                            <Button
                              size="sm"
                              disabled={update.isPending}
                              onClick={() =>
                                update.mutate({ recommendationId: rec.id, status: 'implemented' })
                              }
                            >
                              Mark done
                            </Button>
                          </div>
                        </RoleGate>
                      ) : (
                        <RoleGate minRole="editor">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={update.isPending}
                            onClick={() =>
                              update.mutate({ recommendationId: rec.id, status: 'open' })
                            }
                          >
                            Reopen
                          </Button>
                        </RoleGate>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
              {data.total > PAGE_SIZE ? (
                <Pagination
                  page={page}
                  size={PAGE_SIZE}
                  total={data.total}
                  onPageChange={setPage}
                  className="border-t px-5 py-3"
                />
              ) : null}
            </Panel>
          )}
        </QueryView>
      </div>
    </>
  );
}
