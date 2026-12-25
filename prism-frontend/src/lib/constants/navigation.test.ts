import { describe, expect, it } from 'vitest';

import { activeNavItem, activeNavTab, NAV_ITEMS, type NavTab } from '@/lib/constants/navigation';

describe('navigation', () => {
  it('finds the menu entry for pages, tabs and detail pages', () => {
    expect(activeNavItem('/dashboard')?.label).toBe('Dashboard');
    expect(activeNavItem('/forecasts')?.label).toBe('Costs');
    expect(activeNavItem('/caps')?.label).toBe('Alerts & budgets');
    expect(activeNavItem('/accounts/123')?.label).toBe('Connections');
    expect(activeNavItem('/onboarding')).toBeUndefined();
  });

  it('opens the first tab, and lists every address once', () => {
    for (const item of NAV_ITEMS.filter((entry) => entry.tabs)) {
      expect(activeNavTab(item.href)).toBe(item.tabs?.[0]);
    }
    const hrefs = NAV_ITEMS.flatMap((item): NavTab[] => item.tabs ?? [item]).map(
      (page) => page.href,
    );
    expect(new Set(hrefs).size).toBe(hrefs.length);
  });
});
