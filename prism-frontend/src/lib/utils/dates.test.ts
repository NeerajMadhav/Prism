import { describe, expect, it } from 'vitest';

import { formatDay, formatMonth, shiftMonth } from '@/lib/utils/dates';

describe('month helpers', () => {
  it('crosses year boundaries', () => {
    expect(shiftMonth('2026-01', -1)).toBe('2025-12');
    expect(shiftMonth('2026-12', 1)).toBe('2027-01');
  });

  it('does not shift calendar days into the viewer timezone', () => {
    expect(formatDay('2026-11-01')).toBe('Nov 1');
    expect(formatMonth('2026-11')).toBe('November 2026');
  });
});
