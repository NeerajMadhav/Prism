/** PRISM FinOps — add or edit an allocation rule: "spend where X counts as Y". */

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
import { useSaveRule } from '@/lib/hooks/useVirtualTags';
import { ALL_PROVIDERS, getProviderLabel } from '@/lib/utils/providers';
import type { AllocationRule, RuleField, RuleOperator } from '@/types/virtual-tags';

export const FIELD_OPTIONS: SelectOption<RuleField>[] = [
  { value: 'account_id', label: 'Account' },
  { value: 'service', label: 'Service' },
  { value: 'provider', label: 'Provider' },
  { value: 'region', label: 'Region' },
];
const OPERATOR_OPTIONS: SelectOption<RuleOperator>[] = [
  { value: 'contains', label: 'contains' },
  { value: 'equals', label: 'is exactly' },
  { value: 'starts_with', label: 'starts with' },
];

/** The rule's condition in this form's terms, or null for one only the API can express. */
export function editableCondition(rule: AllocationRule) {
  const [condition, ...more] = rule.conditions;
  if (!condition || more.length > 0) return null;
  const field = FIELD_OPTIONS.find((o) => o.value === condition.field)?.value;
  const operator = OPERATOR_OPTIONS.find(
    (o) => o.value === (condition.operator ?? condition.op),
  )?.value;
  return field && operator ? { field, operator, value: condition.value ?? '' } : null;
}

interface RuleDialogProps {
  orgId: string;
  /** Set to edit; leave out to add. */
  rule?: AllocationRule;
  defaultKey: string;
  onClose: () => void;
}

export function RuleDialog({ orgId, rule, defaultKey, onClose }: RuleDialogProps) {
  const accounts = useAccounts(orgId).data?.items ?? [];
  const current = rule ? editableCondition(rule) : null;
  const save = useSaveRule(orgId, rule?.id);
  const [field, setField] = useState<RuleField>(current?.field ?? 'account_id');
  const [operator, setOperator] = useState<RuleOperator>(current?.operator ?? 'contains');
  const [value, setValue] = useState(current?.value ?? '');
  const [tagKey, setTagKey] = useState(rule?.tag_key ?? defaultKey);
  const [tagValue, setTagValue] = useState(rule?.tag_value ?? '');

  const choices: SelectOption<string>[] | null =
    field === 'account_id'
      ? accounts.map((a) => ({ value: a.id, label: a.name }))
      : field === 'provider'
        ? ALL_PROVIDERS.map((p) => ({ value: p, label: getProviderLabel(p) }))
        : null;
  const valid = value.trim() && tagKey.trim() && tagValue.trim();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid) return;
    const shown = choices?.find((c) => c.value === value)?.label ?? value.trim();
    save.mutate(
      {
        name: `${shown} → ${tagValue.trim()}`.slice(0, 128),
        tag_key: tagKey.trim(),
        tag_value: tagValue.trim(),
        conditions: [{ field, operator: choices ? 'equals' : operator, value: value.trim() }],
      },
      { onSuccess: onClose },
    );
  }

  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{rule ? 'Edit rule' : 'Assign spend'}</DialogTitle>
            <DialogDescription>
              Applies to past and new costs. It wins over tags from the provider.
            </DialogDescription>
          </DialogHeader>
          <Field id="rule-field" label="Costs where">
            <div className="flex flex-col gap-2 sm:flex-row">
              <SelectMenu
                id="rule-field"
                label="Costs where"
                value={field}
                options={FIELD_OPTIONS}
                onChange={(next) => {
                  setField(next);
                  setValue('');
                }}
                className="w-full"
              />
              {choices ? null : (
                <SelectMenu
                  label="Comparison"
                  value={operator}
                  options={OPERATOR_OPTIONS}
                  onChange={setOperator}
                  className="w-full"
                />
              )}
            </div>
          </Field>
          {choices ? (
            <SelectMenu
              label="Value"
              value={value || null}
              options={choices}
              onChange={setValue}
              placeholder="Choose…"
              disabled={choices.length === 0}
              className="w-full"
            />
          ) : (
            <Input
              aria-label="Value"
              maxLength={256}
              placeholder={field === 'service' ? 'For example: EC2' : 'For example: eu-'}
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="rule-key" label="Count as" help="The grouping, such as team or product.">
              <Input
                id="rule-key"
                maxLength={64}
                value={tagKey}
                onChange={(e) => setTagKey(e.target.value)}
              />
            </Field>
            <Field id="rule-value" label="Name">
              <Input
                id="rule-value"
                maxLength={128}
                placeholder="Platform"
                value={tagValue}
                onChange={(e) => setTagValue(e.target.value)}
              />
            </Field>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!valid || save.isPending}>
              {rule ? 'Save' : 'Add rule'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
