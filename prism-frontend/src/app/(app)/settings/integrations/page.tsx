/** PRISM FinOps — everything that links PRISM to other software: API keys and webhooks. */

'use client';

import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { ApiKeys } from '@/components/settings/ApiKeys';
import { Webhooks } from '@/components/settings/Webhooks';
import { useOrg } from '@/lib/hooks/useOrg';
import { useIsAtLeast } from '@/lib/hooks/useRole';

export default function IntegrationsPage() {
  const orgId = useOrg()?.id ?? '';
  const isAdmin = useIsAtLeast('admin');
  if (!isAdmin) return <EmptyState title="Admins only" message="Ask an admin to set this up." />;
  return (
    <>
      <PageHeader title="Integrations" description="Link PRISM to your other software." />
      <div className="space-y-6">
        <ApiKeys orgId={orgId} />
        <Webhooks orgId={orgId} />
      </div>
    </>
  );
}
