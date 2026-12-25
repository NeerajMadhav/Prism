/** PRISM FinOps — alert severity, always icon plus word. */

import { AlertTriangle, Info, OctagonAlert } from 'lucide-react';

import { cn } from '@/lib/utils';

const LEVELS = {
  critical: { label: 'Critical', icon: OctagonAlert, className: 'text-danger' },
  warning: { label: 'Warning', icon: AlertTriangle, className: 'text-warning' },
  info: { label: 'Info', icon: Info, className: 'text-muted-foreground' },
};

export function SeverityBadge({ severity }: { severity?: string }) {
  const level = LEVELS[severity as keyof typeof LEVELS] ?? LEVELS.info;
  const Icon = level.icon;
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-xs font-semibold', level.className)}>
      <Icon className="size-3.5" aria-hidden />
      {level.label}
    </span>
  );
}
