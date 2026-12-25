/** PRISM FinOps — setup guide. */

'use client';

import { PageHeader } from '@/components/common/PageHeader';
import { RoleGate } from '@/components/common/RoleGate';
import { EmptyState } from '@/components/common/EmptyState';
import { SetupChecklist } from '@/components/onboarding/SetupChecklist';
import { useOrg } from '@/lib/hooks/useOrg';

export default function OnboardingPage() {
  const orgId = useOrg()?.id ?? '';
  return (
    <>
      <PageHeader title="Getting started" description="Four steps from sign-up to monthly reports." />
      <RoleGate
        minRole="admin"
        fallback={<EmptyState title="Nothing to set up" message="An admin manages this workspace." />}
      >
        <SetupChecklist orgId={orgId} always />
      </RoleGate>
    </>
  );
}
