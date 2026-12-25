/** PRISM FinOps — main navigation links (desktop sidebar and mobile menu). */

'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { activeNavItem, NAV_ITEMS } from '@/lib/constants/navigation';
import { ROUTES } from '@/lib/constants/routes';
import { useAlertsCount } from '@/lib/hooks/useAlerts';
import { useOrg } from '@/lib/hooks/useOrg';
import { cn } from '@/lib/utils';

interface SidebarNavProps {
  collapsed?: boolean;
  onNavigate?: () => void;
}

export function SidebarNav({ collapsed, onNavigate }: SidebarNavProps) {
  const active = activeNavItem(usePathname())?.href;
  const alerts = useAlertsCount(useOrg()?.id).data?.active ?? 0;

  return (
    <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 py-4">
      <ul className="space-y-0.5">
        {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
          const badge = href === ROUTES.alerts && alerts > 0 ? alerts : null;
          return (
            <li key={href}>
              <Link
                href={href}
                onClick={onNavigate}
                aria-current={active === href ? 'page' : undefined}
                title={collapsed ? label : undefined}
                className={cn(
                  'relative flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring',
                  active === href
                    ? 'bg-sidebar-accent text-accent-foreground'
                    : 'text-sidebar-foreground hover:bg-muted hover:text-foreground',
                  collapsed && 'justify-center px-0',
                )}
              >
                <Icon className="size-4 shrink-0" aria-hidden />
                <span className={cn('truncate', collapsed && 'sr-only')}>{label}</span>
                {badge ? (
                  <span
                    className={cn(
                      'rounded-full bg-destructive px-1.5 text-xs leading-5 font-semibold text-white tabular-nums dark:text-black',
                      collapsed ? 'absolute top-0 right-0 text-[10px] leading-4' : 'ml-auto',
                    )}
                  >
                    {badge > 99 ? '99+' : badge}
                    <span className="sr-only"> active</span>
                  </span>
                ) : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
