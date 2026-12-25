import { describe, expect, it } from 'vitest';

import { freshnessText } from '@/components/common/DataFreshness';
import type { ProviderFreshness } from '@/types/costs';

const row = (
  provider: ProviderFreshness['provider'],
  day: string | null,
  is_complete = false,
): ProviderFreshness => ({ provider, complete_through: day, is_complete, delay: '' });

describe('freshnessText', () => {
  it('says nothing about a finished month', () => {
    expect(freshnessText([row('aws', '2026-11-30', true)])).toBe('');
  });

  it('gives one date when providers agree', () => {
    expect(freshnessText([row('aws', '2026-12-23'), row('azure', '2026-12-23')])).toBe(
      'Costs are complete up to Dec 23. Newer days can still rise.',
    );
  });

  it('names the providers when they differ, newest first', () => {
    const rows = [row('snowflake', '2026-12-21'), row('aws', '2026-12-23'), row('gcp', null)];
    expect(freshnessText(rows)).toBe(
      'Costs are complete up to Dec 23 for AWS; Dec 21 for Snowflake; no day yet for Google Cloud. Newer days can still rise.',
    );
  });
});
