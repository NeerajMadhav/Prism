/**
 * PRISM FinOps — add or edit a connection in one form.
 *
 * What: platform, permissions to copy, credentials, then "Test and save".
 * Why one button: the server tests every permission before it stores anything, so a connection
 * in the list is one that worked. What is missing is shown here and the form keeps its content.
 */

'use client';

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';

import { CredentialFields } from '@/components/accounts/CredentialFields';
import { PermissionBlocks } from '@/components/accounts/PermissionBlocks';
import { PermissionResult } from '@/components/accounts/PermissionResult';
import { Field } from '@/components/common/Field';
import { ProviderBadge } from '@/components/common/ProviderBadge';
import { QueryView } from '@/components/common/QueryView';
import { SyncBadge } from '@/components/common/SyncBadge';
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
import { connectionFailure } from '@/lib/api/accounts';
import {
  isSyncing,
  useAccount,
  useConnectAccount,
  useConnectionSetup,
  useUpdateAccount,
} from '@/lib/hooks/useAccounts';
import { cn } from '@/lib/utils';
import { buildCredentials, defaultValues } from '@/lib/utils/credentials';
import type { KeyPair } from '@/lib/utils/keyPair';
import { getProviderLabel, PROVIDER_INFO, PROVIDER_ORDER } from '@/lib/utils/providers';
import type { CloudAccount, ConnectionTest, Provider } from '@/types/accounts';

interface ConnectionDialogProps {
  orgId: string;
  /** Set to edit; leave out to add. */
  account?: CloudAccount;
  onClose: () => void;
}

function Section({ title, help, children }: { title: string; help?: string; children: ReactNode }) {
  return (
    <section className="space-y-3 border-t pt-4">
      <div>
        <h3 className="text-sm font-medium">{title}</h3>
        {help ? <p className="mt-0.5 text-sm text-muted-foreground">{help}</p> : null}
      </div>
      {children}
    </section>
  );
}

function Connected({ orgId, accountId }: { orgId: string; accountId: string }) {
  const account = useAccount(orgId, accountId);
  return (
    <QueryView query={account}>
      {(data) => (
        <div className="space-y-2 text-sm">
          <SyncBadge status={data.last_sync_status} />
          <p className="break-words text-muted-foreground">
            {data.last_sync_status === 'failed'
              ? data.error_message
              : data.last_sync_status === 'success'
                ? `${data.records_synced.toLocaleString()} cost records read.`
                : isSyncing(data.last_sync_status) || data.last_sync_status === 'never'
                  ? 'Reading your costs. This can take a few minutes; you can close this window.'
                  : null}
          </p>
        </div>
      )}
    </QueryView>
  );
}

export function ConnectionDialog({ orgId, account, onClose }: ConnectionDialogProps) {
  const [provider, setProvider] = useState<Provider>(account?.provider ?? 'aws');
  const [values, setValues] = useState(() => defaultValues(provider));
  const [keyPair, setKeyPair] = useState<KeyPair | null>(null);
  const [name, setName] = useState(account?.name ?? '');
  const [scope, setScope] = useState('production');
  const [replacing, setReplacing] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<ConnectionTest | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const result = useRef<HTMLDivElement>(null);

  const setup = useConnectionSetup(orgId, provider);
  const connect = useConnectAccount(orgId);
  const update = useUpdateAccount(orgId, account?.id ?? '');
  const busy = connect.isPending || update.isPending;
  const needsCredentials = !account || replacing;
  // The server knows this org's external ID; people only edit it for a role they already have.
  const formValues = {
    ...values,
    ...(provider === 'aws' && values.external_id === ''
      ? { external_id: setup.data?.external_id ?? '' }
      : {}),
  };

  useEffect(() => {
    if (failure) result.current?.scrollIntoView({ block: 'start' });
  }, [failure]);

  function reset(next: Provider) {
    setProvider(next);
    setValues(defaultValues(next));
    setKeyPair(null);
    setErrors({});
    setFailure(null);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const built = needsCredentials
      ? buildCredentials(provider, formValues)
      : { credentials: undefined, errors: {} };
    const problems: Record<string, string> = { ...built.errors };
    if (!name.trim()) problems.display_name = 'Name is required';
    if (!account && !scope.trim()) problems.scope = 'Environment is required';
    setErrors(problems);
    setFailure(null);
    if (Object.keys(problems).length > 0) return;
    try {
      if (account) {
        await update.mutateAsync({ display_name: name.trim(), credentials: built.credentials });
        onClose();
        return;
      }
      const created = await connect.mutateAsync({
        provider,
        display_name: name.trim(),
        scope: scope.trim(),
        credentials: built.credentials ?? {},
      });
      // The secrets are stored on the server now; do not keep them in the page.
      reset(provider);
      setName('');
      setCreatedId(created.id);
    } catch (error) {
      setFailure(connectionFailure(error));
    }
  }

  if (createdId) {
    return (
      <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Connection saved</DialogTitle>
            <DialogDescription>
              The test passed. It now syncs by itself, several times a day.
            </DialogDescription>
          </DialogHeader>
          <Connected orgId={orgId} accountId={createdId} />
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreatedId(null)}>
              Add another
            </Button>
            <Button onClick={onClose}>Done</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );
  }

  return (
    // A stray click outside must not throw away half a form; Cancel and Esc still close it.
    <Dialog
      open
      disablePointerDismissal
      onOpenChange={(open) => (open || busy ? undefined : onClose())}
    >
      <DialogContent className="sm:max-w-2xl">
        <form onSubmit={submit} className="grid min-w-0 grid-cols-1 gap-4" noValidate>
          <DialogHeader>
            <DialogTitle>{account ? 'Edit connection' : 'Add connection'}</DialogTitle>
            <DialogDescription>
              {account
                ? 'Change the name, or replace the credentials.'
                : 'PRISM only reads costs. It can never change anything in your account.'}
            </DialogDescription>
          </DialogHeader>

          {account ? (
            <ProviderBadge provider={account.provider} />
          ) : (
            <fieldset disabled={busy}>
              <legend className="mb-2 text-sm font-medium">Platform</legend>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {PROVIDER_ORDER.map((item) => (
                  <label
                    key={item}
                    className={cn(
                      'flex cursor-pointer items-center rounded-lg border px-3 py-2 has-focus-visible:ring-2 has-focus-visible:ring-ring',
                      item === provider ? 'border-primary bg-accent' : 'hover:bg-muted',
                    )}
                  >
                    <input
                      type="radio"
                      name="provider"
                      className="sr-only"
                      checked={item === provider}
                      onChange={() => reset(item)}
                    />
                    <ProviderBadge provider={item} />
                  </label>
                ))}
              </div>
              <p className="mt-2 text-sm text-muted-foreground">{PROVIDER_INFO[provider].text}</p>
            </fieldset>
          )}

          <div className={cn('grid gap-4', account ? null : 'sm:grid-cols-2')}>
            <Field id="account-name" label="Name" error={errors.display_name}>
              <Input
                id="account-name"
                maxLength={200}
                placeholder={`Production ${getProviderLabel(provider)}`}
                value={name}
                aria-invalid={Boolean(errors.display_name)}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
            {account ? null : (
              <Field id="account-scope" label="Environment" error={errors.scope}>
                <Input
                  id="account-scope"
                  maxLength={200}
                  value={scope}
                  aria-invalid={Boolean(errors.scope)}
                  onChange={(e) => setScope(e.target.value)}
                />
              </Field>
            )}
          </div>

          {account ? (
            <div className="flex items-center gap-2">
              <Checkbox
                id="replace-credentials"
                checked={replacing}
                onCheckedChange={(checked) => {
                  reset(provider);
                  setReplacing(checked === true);
                }}
              />
              <Label htmlFor="replace-credentials">Replace the credentials</Label>
            </div>
          ) : null}

          {needsCredentials ? (
            <>
              <Section
                title="Give PRISM read access"
                help={`Do this in your own ${getProviderLabel(provider)} account.`}
              >
                <QueryView query={setup} skeleton="chart">
                  {(data) => (
                    <PermissionBlocks
                      setup={data}
                      keyPair={keyPair}
                      onKeyPair={(pair) => {
                        setKeyPair(pair);
                        setValues({ ...values, private_key: pair.privateKey });
                      }}
                    />
                  )}
                </QueryView>
              </Section>
              <Section title="Enter the credentials" help="Stored encrypted and never shown again.">
                <div className="space-y-4">
                  <CredentialFields
                    provider={provider}
                    values={formValues}
                    errors={errors}
                    onChange={setValues}
                  />
                </div>
              </Section>
            </>
          ) : null}

          <div ref={result} role="alert" className="scroll-mt-4">
            {failure ? <PermissionResult result={failure} failedTitle="Not saved" /> : null}
          </div>

          <DialogFooter className="sticky -bottom-4 bg-muted sm:items-center">
            {busy && needsCredentials ? (
              <p className="mr-auto text-sm text-muted-foreground">
                Testing every permission. This can take a minute.
              </p>
            ) : null}
            <Button variant="outline" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy}>
              {needsCredentials ? (busy ? 'Testing…' : 'Test and save') : 'Save'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
