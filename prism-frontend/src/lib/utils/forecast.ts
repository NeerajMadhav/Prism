/**
 * Month-end total across providers.
 *
 * A newly connected provider has no forecast for its first days. Its spend so far still counts,
 * otherwise the forecast would show less than what is already spent.
 */

import type { Provider } from '@/types/api';

export function monthEndTotal(
  forecasts: { provider: Provider; projected_total: number }[],
  spent: { provider: Provider; total: number }[],
): number | null {
  if (forecasts.length === 0) return null;
  const totals = new Map<Provider, number>(spent.map((row) => [row.provider, row.total]));
  for (const row of forecasts) {
    totals.set(row.provider, Math.max(row.projected_total, totals.get(row.provider) ?? 0));
  }
  return [...totals.values()].reduce((sum, total) => sum + total, 0);
}
