/** PRISM FinOps — create or edit a budget. What a budget covers is fixed once created. */

'use client';

import { useState, type FormEvent } from 'react';

import { Field } from '@/components/common/Field';
import { SelectMenu, type SelectOption } from '@/components/common/SelectMenu';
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
import { useAccounts } from '@/lib/hooks/useAccounts';
import { useCreateCap, useUpdateCap } from '@/lib/hooks/useCaps';
import { useCostsByService } from '@/lib/hooks/useCosts';
import { ALL_PROVIDERS, getProviderLabel } from '@/lib/utils/providers';
import type { Provider } from '@/types/api';
import type { BudgetCap, CapScope } from '@/types/caps';

const SCOPE_OPTIONS: SelectOption<CapScope>[] = [
  { value: 'platform', label: 'A provider' },
  { value: 'account', label: 'One account' },
  { value: 'service', label: 'One service' },
];

interface BudgetDialogProps {
  orgId: string;
  /** Set to edit; leave out to create. */
  cap?: BudgetCap;
  onClose: () => void;
}

export function BudgetDialog({ orgId, cap, onClose }: BudgetDialogProps) {
  const accounts = useAccounts(orgId).data?.items ?? [];
  const services = useCostsByService(orgId).data ?? [];
  const create = useCreateCap(orgId);
  const update = useUpdateCap(orgId);
  const [name, setName] = useState(cap?.name ?? '');
  const [amount, setAmount] = useState(cap ? String(cap.amount) : '');
  const [scope, setScope] = useState<CapScope>('platform');
  const [target, setTarget] = useState<string | null>(null);

  const targets: Record<CapScope, SelectOption<string>[]> = {
    platform: ALL_PROVIDERS.filter((p) => accounts.some((a) => a.provider === p)).map((p) => ({ value: p, label: getProviderLabel(p) })),
    account: accounts.map((a) => ({ value: a.id, label: a.name })),
    service: [...new Set(services.map((s) => s.service))].map((s) => ({ value: s, label: s })),
  };
  const amountValue = Number(amount);
  const valid = name.trim() !== '' && amountValue > 0 && (cap || target);
  const pending = create.isPending || update.isPending;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid) return;
    if (cap) {
      update.mutate({ capId: cap.id, name: name.trim(), amount: amountValue }, { onSuccess: onClose });
      return;
    }
    create.mutate(
      {
        name: name.trim(),
        scope,
        amount: amountValue,
        provider: scope === 'platform' ? (target as Provider) : undefined,
        account_id: scope === 'account' ? (target ?? undefined) : undefined,
        service: scope === 'service' ? (target ?? undefined) : undefined,
      },
      { onSuccess: onClose },
    );
  }

  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{cap ? 'Edit budget' : 'New monthly budget'}</DialogTitle>
            <DialogDescription>
              You get an alert at 75%, 90%, 100%, 125% and 150%, unless turned off in notification
              settings.
            </DialogDescription>
          </DialogHeader>
          {cap ? null : (
            <>
              <Field id="budget-scope" label="What does it cover?">
                <SelectMenu
                  id="budget-scope"
                  label="What does it cover?"
                  value={scope}
                  options={SCOPE_OPTIONS}
                  onChange={(next) => {
                    setScope(next);
                    setTarget(null);
                  }}
                  className="w-full"
                />
              </Field>
              <Field
                id="budget-target"
                label={scope === 'platform' ? 'Provider' : scope === 'account' ? 'Account' : 'Service'}
                help={
                  targets[scope].length === 0
                    ? scope !== 'service'
                      ? 'Connect an account first.'
                      : 'Services appear after the first sync with spend this month.'
                    : undefined
                }
              >
                <SelectMenu
                  id="budget-target"
                  label="Budget target"
                  value={target}
                  options={targets[scope]}
                  onChange={setTarget}
                  placeholder="Choose…"
                  disabled={targets[scope].length === 0}
                  className="w-full"
                />
              </Field>
            </>
          )}
          <Field id="budget-name" label="Name">
            <Input
              id="budget-name"
              maxLength={200}
              value={name}
              placeholder="Production AWS"
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field id="budget-amount" label="Amount per month (USD)">
            <Input
              id="budget-amount"
              type="number"
              min="0.01"
              step="0.01"
              value={amount}
              placeholder="5000"
              onChange={(e) => setAmount(e.target.value)}
            />
          </Field>
          <DialogFooter>
            <Button variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!valid || pending}>
              {cap ? 'Save' : 'Create budget'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
