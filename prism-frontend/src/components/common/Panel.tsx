/** PRISM FinOps — titled content card; the one container used on every page. */

import type { ReactNode } from 'react';

import { cn } from '@/lib/utils';

interface PanelProps {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  /** Let tables and lists touch the card edges. */
  flush?: boolean;
}

export function Panel({ title, description, actions, children, className, flush }: PanelProps) {
  return (
    <section className={cn('min-w-0 rounded-xl border bg-card', className)}>
      {title ? (
        <header className="flex flex-wrap items-start justify-between gap-3 px-5 pt-4 pb-3">
          <div className="min-w-0">
            <h2 className="text-base font-semibold">{title}</h2>
            {description ? (
              <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>
            ) : null}
          </div>
          {actions}
        </header>
      ) : null}
      <div className={cn(flush ? 'border-t' : 'px-5 pb-5', !title && !flush && 'pt-5', !title && flush && 'border-t-0')}>
        {children}
      </div>
    </section>
  );
}
