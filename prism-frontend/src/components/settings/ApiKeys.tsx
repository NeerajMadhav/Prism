/** PRISM FinOps — API keys: read-only access for other programs. */

'use client';

import { KeyRound, Plus } from 'lucide-react';
import { useState, type FormEvent } from 'react';

import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CopyBlock } from '@/components/common/CopyBlock';
import { EmptyState } from '@/components/common/EmptyState';
import { Field } from '@/components/common/Field';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from '@/lib/hooks/useApiKeys';
import { formatRelative } from '@/lib/utils/dates';
import type { ApiKey, ApiKeyScope } from '@/types/api-keys';

const SCOPES: { value: ApiKeyScope; label: string }[] = [
  { value: 'cost.read', label: 'Costs' },
  { value: 'alerts.read', label: 'Alerts' },
  { value: 'reports.read', label: 'Reports' },
];

function scopeLabel(scope: string): string {
  return SCOPES.find((item) => item.value === scope)?.label ?? scope;
}

function NewKeyDialog({ orgId, onClose }: { orgId: string; onClose: () => void }) {
  const create = useCreateApiKey(orgId);
  const [name, setName] = useState('');
  const [scopes, setScopes] = useState<ApiKeyScope[]>(['cost.read']);
  const valid = name.trim() !== '' && scopes.length > 0;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) create.mutate({ name: name.trim(), scopes });
  }

  return (
    <Dialog open disablePointerDismissal onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        {create.data ? (
          <>
            <DialogHeader>
              <DialogTitle>Copy your key now</DialogTitle>
              <DialogDescription>
                It is shown only this once. Keep it like a password.
              </DialogDescription>
            </DialogHeader>
            <CopyBlock label={create.data.name} value={create.data.raw_key} />
            <DialogFooter>
              <Button onClick={onClose}>I have copied it</Button>
            </DialogFooter>
          </>
        ) : (
          <form onSubmit={submit} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>New API key</DialogTitle>
              <DialogDescription>
                A key can only read. It can never change anything.
              </DialogDescription>
            </DialogHeader>
            <Field
              id="key-name"
              label="Name"
              help="What will use it, so you can recognise it later."
            >
              <Input
                id="key-name"
                maxLength={100}
                placeholder="Finance dashboard"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
            <fieldset className="space-y-2.5">
              <legend className="mb-2 text-sm font-medium">Can read</legend>
              {SCOPES.map(({ value, label }) => (
                <div key={value} className="flex items-center gap-2">
                  <Checkbox
                    id={`scope-${value}`}
                    checked={scopes.includes(value)}
                    onCheckedChange={(checked) =>
                      setScopes(
                        checked === true ? [...scopes, value] : scopes.filter((s) => s !== value),
                      )
                    }
                  />
                  <Label htmlFor={`scope-${value}`} className="font-normal">
                    {label}
                  </Label>
                </div>
              ))}
            </fieldset>
            <DialogFooter>
              <Button variant="outline" onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" disabled={!valid || create.isPending}>
                Create key
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function ApiKeys({ orgId }: { orgId: string }) {
  const keys = useApiKeys(orgId);
  const revoke = useRevokeApiKey(orgId);
  const [adding, setAdding] = useState(false);
  const [deleting, setDeleting] = useState<ApiKey | null>(null);
  const active = keys.data?.items.filter((key) => !key.revoked_at) ?? [];
  const addButton = (
    <Button onClick={() => setAdding(true)}>
      <Plus aria-hidden />
      New API key
    </Button>
  );

  return (
    <>
      <Panel
        title="API keys"
        description="Let other programs read your costs, alerts and reports."
        actions={active.length > 0 ? addButton : null}
        flush
      >
        <QueryView
          query={keys}
          skeleton="table"
          isEmpty={() => active.length === 0}
          empty={
            <EmptyState
              icon={KeyRound}
              title="No API keys"
              message="Create one when a program needs PRISM’s numbers."
              action={addButton}
            />
          }
        >
          {() => (
            <ul className="divide-y">
              {active.map((key) => (
                <li
                  key={key.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{key.name}</p>
                    <p className="text-sm text-muted-foreground">
                      <span className="font-mono text-xs">prism_{key.key_prefix}…</span> · Reads{' '}
                      {key.scopes.map(scopeLabel).join(', ').toLowerCase()} ·{' '}
                      {key.last_used ? `Used ${formatRelative(key.last_used)}` : 'Never used'}
                    </p>
                  </div>
                  <Button variant="ghost" size="sm" onClick={() => setDeleting(key)}>
                    Delete
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </QueryView>
      </Panel>
      {adding ? <NewKeyDialog orgId={orgId} onClose={() => setAdding(false)} /> : null}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => (open ? undefined : setDeleting(null))}
        title={`Delete ${deleting?.name}?`}
        description="Whatever uses this key loses access at once. This cannot be undone."
        confirmLabel="Delete"
        destructive
        loading={revoke.isPending}
        onConfirm={() => {
          if (deleting) revoke.mutate(deleting.id, { onSuccess: () => setDeleting(null) });
        }}
      />
    </>
  );
}
