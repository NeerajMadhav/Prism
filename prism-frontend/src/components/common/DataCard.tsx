/** PRISM FinOps — single headline number. */

import type { ReactNode } from 'react';

import { cn } from '@/lib/utils';

interface DataCardProps {
  title: string;
  value: ReactNode;
  subtitle?: ReactNode;
  className?: string;
}

export function DataCard({ title, value, subtitle, className }: DataCardProps) {
  return (
    <div className={cn('rounded-xl border bg-card px-5 py-4', className)}>
      <p className="text-sm text-muted-foreground">{title}</p>
      <p className="mt-1.5 text-2xl font-semibold tracking-tight">{value}</p>
      {subtitle ? <div className="mt-1.5 text-sm text-muted-foreground">{subtitle}</div> : null}
    </div>
  );
}
