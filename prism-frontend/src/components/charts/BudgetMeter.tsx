/** PRISM FinOps — spend against a budget; the fill changes at the alert points. */

import { cn } from '@/lib/utils';

export function BudgetMeter({ pct, label }: { pct: number; label: string }) {
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.min(Math.max(Math.round(pct), 0), 100)}
      aria-valuetext={`${Math.round(pct)}% used`}
      className="h-2 overflow-hidden rounded-full bg-muted"
    >
      <div
        className={cn(
          'h-full rounded-full',
          pct >= 100 ? 'bg-danger' : pct >= 75 ? 'bg-warning' : 'bg-primary',
        )}
        style={{ width: `${Math.min(Math.max(pct, 0), 100)}%` }}
      />
    </div>
  );
}
