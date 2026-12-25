/** PRISM FinOps — cloud provider name with its chart color. */

import { cn } from '@/lib/utils';
import { getProviderColor, getProviderLabel } from '@/lib/utils/providers';

interface ProviderBadgeProps {
  provider: string;
  className?: string;
}

export function ProviderBadge({ provider, className }: ProviderBadgeProps) {
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-sm whitespace-nowrap', className)}>
      <span
        className="size-2.5 shrink-0 rounded-[3px]"
        style={{ backgroundColor: getProviderColor(provider) }}
        aria-hidden
      />
      {getProviderLabel(provider)}
    </span>
  );
}
