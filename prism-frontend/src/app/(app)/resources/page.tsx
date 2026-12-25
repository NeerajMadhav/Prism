/** PRISM FinOps — resource inventory found by the last sync. */

'use client';

import { Boxes } from 'lucide-react';
import { useState } from 'react';

import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Pagination } from '@/components/common/Pagination';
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
import { useOrg } from '@/lib/hooks/useOrg';
import { useResources } from '@/lib/hooks/useResources';

const PAGE_SIZE = 50;

export default function ResourcesPage() {
  const orgId = useOrg()?.id ?? '';
  const [page, setPage] = useState(1);
  const resources = useResources(orgId, { page, size: PAGE_SIZE });

  return (
    <>
      <PageHeader
        title="Resources"
        description="Machines, disks and warehouses found in your accounts. Unused ones cost money for nothing."
      />
      <Panel flush>
        <QueryView
          query={resources}
          skeleton="table"
          isEmpty={(data) => data.items.length === 0}
          empty={
            <EmptyState
              icon={Boxes}
              title="No resources found"
              message="The inventory fills in when a cloud account syncs."
            />
          }
        >
          {(data) => (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-5">Name</TableHead>
                    <TableHead className="hidden md:table-cell">Type</TableHead>
                    <TableHead>Provider</TableHead>
                    <TableHead className="hidden sm:table-cell">Region</TableHead>
                    <TableHead className="pr-5">State</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.items.map((resource) => (
                    <TableRow key={resource.id}>
                      <TableCell
                        className="max-w-36 truncate pl-5 font-medium sm:max-w-72"
                        title={resource.name}
                      >
                        {resource.name}
                        <span className="block truncate text-xs font-normal text-muted-foreground md:hidden">
                          {resource.type}
                        </span>
                      </TableCell>
                      <TableCell className="hidden md:table-cell">{resource.type}</TableCell>
                      <TableCell>
                        <ProviderBadge provider={resource.provider} />
                      </TableCell>
                      <TableCell className="hidden sm:table-cell">
                        {resource.region || '–'}
                      </TableCell>
                      <TableCell
                        className={resource.is_idle ? 'pr-5 font-medium text-warning' : 'pr-5'}
                      >
                        {resource.is_idle ? 'Unused' : 'In use'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {data.total > PAGE_SIZE ? (
                <Pagination
                  page={page}
                  size={PAGE_SIZE}
                  total={data.total}
                  onPageChange={setPage}
                  className="border-t px-5 py-3"
                />
              ) : null}
            </>
          )}
        </QueryView>
      </Panel>
    </>
  );
}
