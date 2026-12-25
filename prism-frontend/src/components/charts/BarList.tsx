/** PRISM FinOps — ranked amounts with proportional bars and the value on every row. */

import type { ReactNode } from 'react';

import { formatUsd } from '@/lib/utils/currency';

interface BarListProps {
  items: { key: string; label: ReactNode; value: number; color: string }[];
  /** Show each amount's part of the whole; only when the list is complete. */
  share?: boolean;
}

function formatShare(part: number): string {
  const pct = Math.round(part * 100);
  return pct === 0 && part > 0 ? '<1%' : `${pct}%`;
}

export function BarList({ items, share }: BarListProps) {
  const max = Math.max(...items.map((item) => item.value), 0);
  const total = items.reduce((sum, item) => sum + item.value, 0);
  return (
    <ul className="space-y-3">
      {items.map((item) => (
        <li key={item.key}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="min-w-0 truncate">{item.label}</span>
            <span className="shrink-0 font-medium tabular-nums">
              {formatUsd(item.value)}
              {share && total > 0 ? (
                <span className="ml-2 inline-block w-9 text-right font-normal text-muted-foreground">
                  {formatShare(item.value / total)}
                </span>
              ) : null}
            </span>
          </div>
          <div className="mt-1.5 h-1.5 rounded-full bg-muted" aria-hidden>
            <div
              className="h-full rounded-full"
              style={{
                width: `${max > 0 ? Math.max((item.value / max) * 100, 0) : 0}%`,
                backgroundColor: item.color,
              }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}
