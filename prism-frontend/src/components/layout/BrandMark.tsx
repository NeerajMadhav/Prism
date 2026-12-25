/** PRISM FinOps — logo mark and wordmark. */

import { cn } from '@/lib/utils';

export function BrandMark({ compact, className }: { compact?: boolean; className?: string }) {
  return (
    <span className={cn('flex items-center gap-2 font-semibold tracking-tight', className)}>
      <svg viewBox="0 0 24 24" className="size-6 shrink-0" aria-hidden>
        <path d="M12 2.5 22 20.5H2Z" fill="var(--brand-600)" />
        <path d="M12 2.5 22 20.5H12Z" fill="var(--brand-500)" />
      </svg>
      {compact ? <span className="sr-only">PRISM</span> : 'PRISM'}
    </span>
  );
}
