/** PRISM FinOps — tabs between the pages that share one menu entry (see navigation.ts). */

'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useRef } from 'react';

import { activeNavItem, activeNavTab } from '@/lib/constants/navigation';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import { cn } from '@/lib/utils';

export function SectionTabs() {
  const pathname = usePathname();
  const isAdmin = useIsAtLeast('admin');
  const nav = useRef<HTMLElement>(null);
  const section = activeNavItem(pathname);
  const active = activeNavTab(pathname);

  // On a phone the tabs scroll sideways; keep the open one in view.
  useEffect(() => {
    nav.current
      ?.querySelector('[aria-current=page]')
      ?.scrollIntoView({ block: 'nearest', inline: 'center' });
  }, [pathname, isAdmin]);

  if (!section?.tabs) return null;
  return (
    <nav
      ref={nav}
      aria-label={section.label}
      className="mb-6 flex gap-5 overflow-x-auto overflow-y-hidden border-b"
    >
      {section.tabs
        .filter((tab) => isAdmin || !tab.adminOnly)
        .map((tab) => (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={tab === active ? 'page' : undefined}
            className={cn(
              '-mb-px border-b-2 px-0.5 py-2.5 text-sm font-medium whitespace-nowrap transition-colors',
              tab === active
                ? 'border-primary text-foreground'
                : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            {tab.label}
          </Link>
        ))}
    </nav>
  );
}
