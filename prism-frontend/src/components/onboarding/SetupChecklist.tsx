/**
 * PRISM FinOps — first-run checklist.
 *
 * Every step is ticked from real data, never by clicking, so it always matches the workspace.
 * It disappears once all steps are done.
 */

'use client';

import { ArrowRight, CheckCircle2, Circle } from 'lucide-react';
import Link from 'next/link';

import { Panel } from '@/components/common/Panel';
import { Button } from '@/components/ui/button';
import { ROUTES } from '@/lib/constants/routes';
import { useAccounts } from '@/lib/hooks/useAccounts';
import { useCaps } from '@/lib/hooks/useCaps';
import { useReports } from '@/lib/hooks/useReports';
import { useInvites, useTeam } from '@/lib/hooks/useTeam';
import { cn } from '@/lib/utils';

/** Setup steps with their live state; `null` until everything has loaded. */
export function useSetupSteps(orgId: string) {
  const accounts = useAccounts(orgId).data;
  const caps = useCaps(orgId).data;
  const reports = useReports(orgId).data;
  const team = useTeam(orgId).data;
  const invites = useInvites(orgId, true).data;
  if (!accounts || !caps || !reports || !team || !invites) return null;
  return [
    {
      title: 'Add a connection',
      text: 'Choose the platform, copy the permissions, paste the credentials.',
      href: ROUTES.accountsConnect,
      action: 'Connect',
      done: accounts.items.length > 0,
    },
    {
      title: 'Set a budget',
      text: 'Get an alert when spend reaches 75%, 90% and 100%.',
      href: ROUTES.caps,
      action: 'Set budget',
      done: caps.items.length > 0,
    },
    {
      title: 'Schedule the monthly report',
      text: 'Each finished month is stored and emailed to the people you choose.',
      href: ROUTES.reports,
      action: 'Schedule',
      done: reports.is_active,
    },
    {
      title: 'Give people view access',
      text: 'Viewers see everything and can change nothing.',
      href: ROUTES.settingsTeam,
      action: 'Invite',
      done: team.items.length > 1 || invites.length > 0,
    },
  ];
}

export function SetupChecklist({ orgId, always }: { orgId: string; always?: boolean }) {
  const steps = useSetupSteps(orgId);
  if (!steps) return null;
  const done = steps.filter((step) => step.done).length;
  if (done === steps.length && !always) return null;
  const next = steps.findIndex((step) => !step.done);

  return (
    <Panel title="Set up PRISM" description={`${done} of ${steps.length} steps done`} flush>
      <ol className="divide-y">
        {steps.map((step, index) => (
          <li key={step.title} className="flex items-center gap-3 px-5 py-3.5">
            {step.done ? (
              <CheckCircle2 className="size-5 shrink-0 text-success" aria-label="Done" />
            ) : (
              <Circle className="size-5 shrink-0 text-muted-foreground" aria-label="To do" />
            )}
            <div className="min-w-0 flex-1">
              <p className={cn('text-sm font-medium', step.done && 'text-muted-foreground')}>
                {step.title}
              </p>
              {step.done ? null : <p className="text-sm text-muted-foreground">{step.text}</p>}
            </div>
            {step.done ? null : (
              <Button
                variant={index === next ? 'default' : 'outline'}
                render={<Link href={step.href} />}
              >
                {step.action}
                <ArrowRight aria-hidden />
              </Button>
            )}
          </li>
        ))}
      </ol>
    </Panel>
  );
}
