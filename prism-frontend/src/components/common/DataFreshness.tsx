/**
 * PRISM FinOps — up to which day costs are complete.
 *
 * Providers publish costs at their own speed (AWS about a day, Snowflake up to three), so one
 * date for everything would be wrong. The slowest is named only when they differ.
 */

import { cn } from '@/lib/utils';
import { formatDay } from '@/lib/utils/dates';
import { getProviderLabel } from '@/lib/utils/providers';
import type { ProviderFreshness } from '@/types/costs';

interface DataFreshnessProps {
  rows: ProviderFreshness[] | undefined;
  className?: string;
}

/** `Complete up to Dec 23 for AWS and Azure, Dec 21 for Snowflake.` Empty when all is final. */
export function freshnessText(rows: ProviderFreshness[]): string {
  const open = rows.filter((row) => !row.is_complete);
  if (open.length === 0) return '';
  const byDay = new Map<string, string[]>();
  for (const row of rows) {
    const key = row.complete_through ?? '';
    byDay.set(key, [...(byDay.get(key) ?? []), getProviderLabel(row.provider)]);
  }
  const names = new Intl.ListFormat('en', { type: 'conjunction' });
  const days = [...byDay].toSorted(([a], [b]) => b.localeCompare(a));
  if (days.length === 1) {
    const day = days[0][0];
    return day
      ? `Costs are complete up to ${formatDay(day)}. Newer days can still rise.`
      : 'No day of this month is complete yet. These costs can still rise.';
  }
  const parts = days.map(([day, providers]) =>
    day
      ? `${formatDay(day)} for ${names.format(providers)}`
      : `no day yet for ${names.format(providers)}`,
  );
  return `Costs are complete up to ${parts.join('; ')}. Newer days can still rise.`;
}

export function DataFreshness({ rows, className }: DataFreshnessProps) {
  const text = rows ? freshnessText(rows) : '';
  return text ? <p className={cn('text-sm text-muted-foreground', className)}>{text}</p> : null;
}
