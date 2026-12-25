/** PRISM FinOps — change in spend; more spend is bad, less is good. */

import { ArrowDown, ArrowUp } from 'lucide-react';

import { cn } from '@/lib/utils';
import { formatDelta } from '@/lib/utils/delta';

interface DeltaBadgeProps {
  pct: number | null;
  /** True when no complete day can be compared yet, which is not the same as new spend. */
  unknown?: boolean;
  className?: string;
}

export function DeltaBadge({ pct, unknown, className }: DeltaBadgeProps) {
  if (unknown) return <span className={cn('text-sm text-muted-foreground', className)}>–</span>;
  if (pct === null || Number.isNaN(pct)) {
    return <span className={cn('text-sm text-muted-foreground', className)}>New</span>;
  }
  const flat = Math.abs(pct) < 0.05;
  const Icon = pct > 0 ? ArrowUp : ArrowDown;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-0.5 text-sm font-medium tabular-nums',
        flat ? 'text-muted-foreground' : pct > 0 ? 'text-danger' : 'text-success',
        className,
      )}
    >
      {flat ? null : <Icon className="size-3.5" aria-hidden />}
      {flat ? 'No change' : formatDelta(pct)}
    </span>
  );
}
