/** PRISM FinOps — add or edit a business metric, and enter its numbers. */

'use client';

import { Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';

import { Field } from '@/components/common/Field';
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
  useMetricValues,
  useRemoveMetricValue,
  useSaveMetric,
  useSetMetricValue,
} from '@/lib/hooks/useMetrics';
import { formatDay } from '@/lib/utils/dates';
import type { UnitCost } from '@/types/metrics';

interface MetricDialogProps {
  orgId: string;
  /** Set to edit; leave out to add. */
  metric?: UnitCost;
  onClose: () => void;
}

export function MetricDialog({ orgId, metric, onClose }: MetricDialogProps) {
  const save = useSaveMetric(orgId, metric?.metric_id);
  const [name, setName] = useState(metric?.metric_name ?? '');
  const [unit, setUnit] = useState(metric?.unit ?? '');
  const valid = name.trim() !== '' && unit.trim() !== '';

  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) save.mutate({ name: name.trim(), unit: unit.trim() }, { onSuccess: onClose });
  }

  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{metric ? 'Edit metric' : 'Add metric'}</DialogTitle>
            <DialogDescription>
              Something your spend pays for. PRISM divides the month’s spend by it.
            </DialogDescription>
          </DialogHeader>
          <Field id="metric-name" label="Name">
            <Input
              id="metric-name"
              maxLength={100}
              placeholder="Orders"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field id="metric-unit" label="One of them is called" help="Shown as “cost per order”.">
            <Input
              id="metric-unit"
              maxLength={50}
              placeholder="order"
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
            />
          </Field>
          <DialogFooter>
            <Button variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!valid || save.isPending}>
              {metric ? 'Save' : 'Add metric'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

interface MetricValuesDialogProps {
  orgId: string;
  metric: UnitCost;
  /** Offered first: today, or the first day of an earlier month. */
  defaultDate: string;
  onClose: () => void;
}

export function MetricValuesDialog({
  orgId,
  metric,
  defaultDate,
  onClose,
}: MetricValuesDialogProps) {
  const values = useMetricValues(orgId, metric.metric_id);
  const save = useSetMetricValue(orgId, metric.metric_id);
  const remove = useRemoveMetricValue(orgId, metric.metric_id);
  const [date, setDate] = useState(defaultDate);
  const [amount, setAmount] = useState('');
  const valid = date !== '' && amount.trim() !== '' && Number(amount) >= 0;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) {
      save.mutate({ date, value: Number(amount) }, { onSuccess: () => setAmount('') });
    }
  }

  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{metric.metric_name}</DialogTitle>
          <DialogDescription>
            One number per day, or one for the whole month. Entering a day again replaces it.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          <Field id="value-date" label="Date">
            <Input
              id="value-date"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </Field>
          <div className="min-w-24 flex-1">
            <Field id="value-amount" label="Number">
              <Input
                id="value-amount"
                type="number"
                min="0"
                step="any"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </Field>
          </div>
          <Button type="submit" disabled={!valid || save.isPending}>
            Save
          </Button>
        </form>
        <QueryView
          query={values}
          skeleton="table"
          isEmpty={(data) => data.length === 0}
          empty={<p className="text-sm text-muted-foreground">No numbers in the last year.</p>}
        >
          {(data) => (
            <ul className="max-h-60 divide-y overflow-y-auto rounded-lg border">
              {data.toReversed().map((entry) => (
                <li
                  key={entry.date}
                  className="flex items-center justify-between gap-3 py-1 pr-1 pl-3 text-sm"
                >
                  <span className="text-muted-foreground">
                    {formatDay(entry.date, 'MMM d, yyyy')}
                  </span>
                  <span className="flex items-center gap-2 tabular-nums">
                    {entry.value.toLocaleString()}
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      disabled={remove.isPending}
                      aria-label={`Delete the number of ${formatDay(entry.date, 'MMM d')}`}
                      onClick={() => remove.mutate(entry.date)}
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </QueryView>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
