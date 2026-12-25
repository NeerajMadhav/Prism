/** PRISM FinOps — who changed what in this workspace. */

'use client';

import { useState } from 'react';

import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Pagination } from '@/components/common/Pagination';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { ACTIVITY_PAGE_SIZE, useActivity } from '@/lib/hooks/useAdmin';
import { useOrg } from '@/lib/hooks/useOrg';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import { describeAction } from '@/lib/utils/activity';
import { formatDateTime } from '@/lib/utils/dates';

export default function ActivityPage() {
  const orgId = useOrg()?.id ?? '';
  const isAdmin = useIsAtLeast('admin');
  const [page, setPage] = useState(1);
  const activity = useActivity(orgId, page, isAdmin);
  if (!isAdmin) return <EmptyState title="Admins only" message="Ask an admin to look this up." />;

  return (
    <>
      <PageHeader title="Activity" description="Sign-ins and changes, kept for 400 days." />
      <Panel flush>
        <QueryView
          query={activity}
          skeleton="table"
          isEmpty={(data) => data.items.length === 0}
          empty={<EmptyState title="Nothing yet" message="Changes show up here." />}
        >
          {(data) => (
            <>
              <ul className="divide-y">
                {data.items.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex flex-col gap-1 px-5 py-3 text-sm sm:flex-row sm:justify-between sm:gap-6"
                  >
                    <div className="min-w-0 wrap-anywhere">
                      <span className="font-medium">{entry.actor ?? 'PRISM'}</span>{' '}
                      {describeAction(entry.action)}
                      {entry.target ? <span className="font-medium"> {entry.target}</span> : null}
                      {entry.detail ? (
                        <span className="block text-muted-foreground">{entry.detail}</span>
                      ) : null}
                    </div>
                    <div className="shrink-0 text-xs text-muted-foreground sm:text-right">
                      <time dateTime={entry.created_at}>{formatDateTime(entry.created_at)}</time>
                      {entry.ip ? <span className="ml-2 sm:ml-0 sm:block">{entry.ip}</span> : null}
                    </div>
                  </li>
                ))}
              </ul>
              {data.total > ACTIVITY_PAGE_SIZE ? (
                <Pagination
                  className="border-t px-5 py-3"
                  page={page}
                  size={ACTIVITY_PAGE_SIZE}
                  total={data.total}
                  onPageChange={setPage}
                />
              ) : null}
            </>
          )}
        </QueryView>
      </Panel>
    </>
  );
}
