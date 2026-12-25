import { describe, expect, it } from 'vitest';
import { monthEndTotal } from './forecast';

describe('monthEndTotal', () => {
  it('is unknown without any forecast', () => {
    expect(monthEndTotal([], [{ provider: 'aws', total: 5 }])).toBeNull();
  });

  it('counts spend of providers that have no forecast yet', () => {
    expect(
      monthEndTotal(
        [{ provider: 'aws', projected_total: 100 }],
        [
          { provider: 'aws', total: 60 },
          { provider: 'openai', total: 25 },
        ],
      ),
    ).toBe(125);
  });

  it('is never below what is already spent', () => {
    expect(
      monthEndTotal([{ provider: 'aws', projected_total: 40 }], [{ provider: 'aws', total: 60 }]),
    ).toBe(60);
  });
});
