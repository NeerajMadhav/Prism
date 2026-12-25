/** PRISM FinOps — webhooks: send every alert to another system. */

'use client';

import { Plus, Webhook } from 'lucide-react';
import { useState, type FormEvent } from 'react';

import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CopyBlock } from '@/components/common/CopyBlock';
import { EmptyState } from '@/components/common/EmptyState';
import { Field } from '@/components/common/Field';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import {
  useCreateWebhook,
  useRemoveWebhook,
  useTestWebhook,
  useUpdateWebhook,
  useWebhooks,
} from '@/lib/hooks/useWebhooks';
import type { OutboundWebhook } from '@/types/webhooks';

// The only event the server sends today.
const EVENTS = ['alert.fired'];

interface WebhookDialogProps {
  orgId: string;
  /** Set to edit; leave out to add. */
  webhook?: OutboundWebhook;
  onClose: () => void;
}

function WebhookDialog({ orgId, webhook, onClose }: WebhookDialogProps) {
  const create = useCreateWebhook(orgId);
  const update = useUpdateWebhook(orgId);
  const [url, setUrl] = useState(webhook?.url ?? '');

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!url.trim()) return;
    if (webhook) {
      update.mutate({ webhookId: webhook.id, url: url.trim() }, { onSuccess: onClose });
    } else {
      create.mutate({ url: url.trim(), events: EVENTS });
    }
  }

  return (
    <Dialog open disablePointerDismissal onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        {create.data ? (
          <>
            <DialogHeader>
              <DialogTitle>Copy the signing secret now</DialogTitle>
              <DialogDescription>
                It is shown only this once. Your system uses it to check that a message really comes
                from PRISM: the X-PRISM-Signature header is the HMAC-SHA256 of the body.
              </DialogDescription>
            </DialogHeader>
            <CopyBlock label="Signing secret" value={create.data.signing_secret} />
            <DialogFooter>
              <Button onClick={onClose}>I have copied it</Button>
            </DialogFooter>
          </>
        ) : (
          <form onSubmit={submit} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>{webhook ? 'Edit webhook' : 'Add webhook'}</DialogTitle>
              <DialogDescription>PRISM sends every alert here as JSON.</DialogDescription>
            </DialogHeader>
            <Field id="webhook-url" label="Address" help="Must start with https://">
              <Input
                id="webhook-url"
                type="url"
                maxLength={2048}
                autoComplete="off"
                placeholder="https://example.com/prism-alerts"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            </Field>
            <DialogFooter>
              <Button variant="outline" onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" disabled={!url.trim() || create.isPending || update.isPending}>
                {webhook ? 'Save' : 'Add webhook'}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function Webhooks({ orgId }: { orgId: string }) {
  const webhooks = useWebhooks(orgId);
  const update = useUpdateWebhook(orgId);
  const test = useTestWebhook(orgId);
  const remove = useRemoveWebhook(orgId);
  const [editing, setEditing] = useState<OutboundWebhook | 'new' | null>(null);
  const [deleting, setDeleting] = useState<OutboundWebhook | null>(null);
  const addButton = (
    <Button onClick={() => setEditing('new')}>
      <Plus aria-hidden />
      Add webhook
    </Button>
  );

  return (
    <>
      <Panel
        title="Webhooks"
        description="Send every alert to your own system, such as a ticket or on-call tool."
        actions={webhooks.data?.items.length ? addButton : null}
        flush
      >
        <QueryView
          query={webhooks}
          skeleton="table"
          isEmpty={(data) => data.items.length === 0}
          empty={
            <EmptyState
              icon={Webhook}
              title="No webhooks"
              message="For Teams or Slack, use Notifications instead."
              action={addButton}
            />
          }
        >
          {(data) => (
            <ul className="divide-y">
              {data.items.map((hook) => (
                <li
                  key={hook.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium break-all">{hook.url}</p>
                    <p className="text-sm text-muted-foreground">
                      {hook.is_active ? 'On' : 'Paused'}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!hook.is_active || test.isPending}
                      onClick={() => test.mutate(hook.id)}
                    >
                      Send test
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={update.isPending}
                      onClick={() =>
                        update.mutate({ webhookId: hook.id, is_active: !hook.is_active })
                      }
                    >
                      {hook.is_active ? 'Pause' : 'Turn on'}
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => setEditing(hook)}>
                      Edit
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setDeleting(hook)}>
                      Delete
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </QueryView>
      </Panel>
      {editing ? (
        <WebhookDialog
          orgId={orgId}
          webhook={editing === 'new' ? undefined : editing}
          onClose={() => setEditing(null)}
        />
      ) : null}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => (open ? undefined : setDeleting(null))}
        title="Delete this webhook?"
        description={`${deleting?.url} gets no more alerts. To stop for a while, use Pause.`}
        confirmLabel="Delete"
        destructive
        loading={remove.isPending}
        onConfirm={() => {
          if (deleting) remove.mutate(deleting.id, { onSuccess: () => setDeleting(null) });
        }}
      />
    </>
  );
}
