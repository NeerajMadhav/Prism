/** PRISM FinOps — send reports, alerts and invites from the workspace's own Microsoft 365 mailbox. */

'use client';

import { useState, type FormEvent } from 'react';

import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { Field } from '@/components/common/Field';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { useMailSettings, useRemoveMail, useTestMail, useUpdateMail } from '@/lib/hooks/useAdmin';
import type { MailSettings } from '@/types/admin';

function MailboxForm({
  orgId,
  settings,
  onDone,
}: {
  orgId: string;
  settings: MailSettings;
  onDone: () => void;
}) {
  const update = useUpdateMail(orgId);
  const [tenant, setTenant] = useState(settings.tenant_id ?? '');
  const [client, setClient] = useState(settings.client_id ?? '');
  const [secret, setSecret] = useState('');
  const [sender, setSender] = useState(settings.sender ?? '');
  // The saved secret only stays valid for the app it was entered for.
  const keepsSecret =
    settings.configured && tenant === settings.tenant_id && client === settings.client_id;
  const valid = tenant.trim() && client.trim() && sender.trim() && (secret || keepsSecret);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid) return;
    update.mutate(
      {
        tenant_id: tenant.trim(),
        client_id: client.trim(),
        client_secret: secret.trim() || undefined,
        sender: sender.trim(),
      },
      { onSuccess: onDone },
    );
  }

  return (
    <form onSubmit={submit} className="max-w-xl space-y-4" noValidate>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
        <li>In the Microsoft Entra admin center, open App registrations and add an app.</li>
        <li>
          Under API permissions, add Microsoft Graph &gt; Application permissions &gt; Mail.Send and
          grant admin consent.
        </li>
        <li>Under Certificates &amp; secrets, create a client secret.</li>
        <li>
          Mail.Send covers every mailbox. Ask your Exchange admin to limit the app to the sender
          below.
        </li>
      </ol>
      <Field id="mail-tenant" label="Directory (tenant) ID">
        <Input id="mail-tenant" value={tenant} onChange={(e) => setTenant(e.target.value)} />
      </Field>
      <Field id="mail-client" label="Application (client) ID">
        <Input id="mail-client" value={client} onChange={(e) => setClient(e.target.value)} />
      </Field>
      <Field
        id="mail-secret"
        label="Client secret"
        help={keepsSecret ? 'Saved. Fill in only to replace it.' : 'Stored encrypted.'}
      >
        <Input
          id="mail-secret"
          type="password"
          autoComplete="new-password"
          value={secret}
          onChange={(e) => setSecret(e.target.value)}
        />
      </Field>
      <Field id="mail-sender" label="Send from">
        <Input
          id="mail-sender"
          type="email"
          placeholder="finops@example.com"
          value={sender}
          onChange={(e) => setSender(e.target.value)}
        />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" disabled={!valid || update.isPending}>
          {update.isPending ? 'Saving…' : 'Save'}
        </Button>
        <Button variant="outline" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function MailboxPanel({ orgId }: { orgId: string }) {
  const mail = useMailSettings(orgId);
  const remove = useRemoveMail(orgId);
  const test = useTestMail(orgId);
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);

  return (
    <Panel
      title="Sending mailbox"
      description="Reports, alerts and invites come from this Microsoft 365 address."
    >
      <QueryView query={mail}>
        {(data) =>
          editing ? (
            <MailboxForm orgId={orgId} settings={data} onDone={() => setEditing(false)} />
          ) : (
            <div className="space-y-4">
              <p className="text-sm break-words">
                {data.configured ? (
                  <>
                    Sending from <strong>{data.sender}</strong>
                  </>
                ) : data.server_mail ? (
                  'Using the mail setup of this server. You can use your own mailbox instead.'
                ) : (
                  'Not set up. PRISM cannot send email yet.'
                )}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant={data.configured || data.server_mail ? 'outline' : 'default'}
                  onClick={() => setEditing(true)}
                >
                  {data.configured ? 'Change' : 'Connect Microsoft 365'}
                </Button>
                {data.configured || data.server_mail ? (
                  <Button variant="outline" disabled={test.isPending} onClick={() => test.mutate()}>
                    {test.isPending ? 'Sending…' : 'Send me a test'}
                  </Button>
                ) : null}
                {data.configured ? (
                  <Button variant="ghost" onClick={() => setConfirming(true)}>
                    Remove
                  </Button>
                ) : null}
              </div>
            </div>
          )
        }
      </QueryView>
      <ConfirmDialog
        open={confirming}
        title="Remove this mailbox?"
        description="Reports, alerts and invites stop unless the server has its own mail setup."
        confirmLabel="Remove"
        destructive
        loading={remove.isPending}
        onOpenChange={setConfirming}
        onConfirm={() => remove.mutate(undefined, { onSuccess: () => setConfirming(false) })}
      />
    </Panel>
  );
}
