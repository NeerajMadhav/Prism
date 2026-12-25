/** PRISM FinOps — sync state of a cloud account, always icon plus word. */

import { CheckCircle2, Circle, Loader2, XCircle } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { SyncStatus } from '@/types/api';

const STATES = {
  success: { label: 'Synced', icon: CheckCircle2, className: 'text-success' },
  running: { label: 'Syncing', icon: Loader2, className: 'text-primary' },
  pending: { label: 'Queued', icon: Loader2, className: 'text-primary' },
  failed: { label: 'Failed', icon: XCircle, className: 'text-danger' },
  never: { label: 'Not synced yet', icon: Circle, className: 'text-muted-foreground' },
} satisfies Record<SyncStatus, unknown>;

export function SyncBadge({ status }: { status: SyncStatus }) {
  const { label, icon: Icon, className } = STATES[status];
  const busy = status === 'running' || status === 'pending';
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-sm font-medium', className)}>
      <Icon className={cn('size-4', busy && 'motion-safe:animate-spin')} aria-hidden />
      {label}
    </span>
  );
}
