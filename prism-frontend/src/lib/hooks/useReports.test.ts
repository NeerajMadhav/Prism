import { describe, expect, it } from 'vitest';

import { reportFileName } from '@/lib/hooks/useReports';
import { logoProblem } from '@/lib/utils/image';

describe('report branding', () => {
  it('names downloads after the company', () => {
    expect(reportFileName(' Acme & Co. ', '2026-11')).toBe('acme-co-cloud-costs-2026-11');
    expect(reportFileName(undefined, '2026-11')).toBe('cloud-costs-2026-11');
  });

  it('accepts only small PNG and JPEG logos', () => {
    expect(logoProblem({ type: 'image/png', size: 1000 })).toBeNull();
    expect(logoProblem({ type: 'image/svg+xml', size: 1000 })).toMatch('PNG or JPEG');
    expect(logoProblem({ type: 'image/jpeg', size: 600_000 })).toMatch('500 KB');
  });
});
