/** PRISM FinOps — workspace name and timezone. */

'use client';

import { useState, type FormEvent } from 'react';

import { Field } from '@/components/common/Field';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { useOrg, useOrgDetail, useUpdateOrg } from '@/lib/hooks/useOrg';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import type { OrgDetail } from '@/types/org';

function OrgForm({ org }: { org: OrgDetail }) {
  const isAdmin = useIsAtLeast('admin');
  const update = useUpdateOrg(org.id);
  const [name, setName] = useState(org.name);
  const [timezone, setTimezone] = useState(org.timezone);
  const zones = ['UTC', ...Intl.supportedValuesOf('timeZone')];
  const validZone = zones.includes(timezone);
  const changed = name.trim() !== org.name || timezone !== org.timezone;

  function submit(event: FormEvent) {
    event.preventDefault();
    update.mutate({ name: name.trim(), timezone });
  }

  return (
    <Panel>
      <form onSubmit={submit} className="max-w-xl space-y-4">
        <Field id="org-name" label="Name" help="Also printed on reports.">
          <Input
            id="org-name"
            maxLength={200}
            value={name}
            disabled={!isAdmin}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        <Field
          id="org-timezone"
          label="Timezone"
          help="For times shown in PRISM. Billing days are always UTC, like at your providers."
          error={validZone ? undefined : 'Choose a timezone from the list'}
        >
          <Input
            id="org-timezone"
            list="timezones"
            value={timezone}
            disabled={!isAdmin}
            aria-invalid={!validZone}
            onChange={(e) => setTimezone(e.target.value)}
          />
          <datalist id="timezones">
            {zones.map((zone) => (
              <option key={zone} value={zone} />
            ))}
          </datalist>
        </Field>
        {isAdmin ? (
          <Button
            type="submit"
            disabled={!changed || !name.trim() || !validZone || update.isPending}
          >
            Save
          </Button>
        ) : (
          <p className="text-sm text-muted-foreground">Only admins can change these.</p>
        )}
      </form>
    </Panel>
  );
}

export default function OrganizationPage() {
  const detail = useOrgDetail(useOrg()?.id);
  return (
    <>
      <PageHeader title="Organization" />
      <QueryView query={detail}>{(org) => <OrgForm key={org.id} org={org} />}</QueryView>
    </>
  );
}
