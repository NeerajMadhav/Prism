/** PRISM FinOps — desktop sidebar. */

'use client';

import { PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import Link from 'next/link';

import { BrandMark } from '@/components/layout/BrandMark';
import { SidebarNav } from '@/components/layout/SidebarNav';
import { Button } from '@/components/ui/button';
import { ROUTES } from '@/lib/constants/routes';
import { useUiStore } from '@/lib/store/uiStore';
import { cn } from '@/lib/utils';

export function Sidebar() {
  const collapsed = useUiStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useUiStore((s) => s.toggleSidebar);
  const Toggle = collapsed ? PanelLeftOpen : PanelLeftClose;

  return (
    <aside
      className={cn(
        'hidden h-full shrink-0 flex-col border-r border-sidebar-border bg-sidebar lg:flex',
        collapsed ? 'w-16' : 'w-60',
      )}
    >
      <Link
        href={ROUTES.dashboard}
        className={cn('flex h-14 shrink-0 items-center px-5', collapsed && 'justify-center px-0')}
      >
        <BrandMark compact={collapsed} />
      </Link>
      <SidebarNav collapsed={collapsed} />
      <div className="border-t border-sidebar-border p-3">
        <Button
          variant="ghost"
          className={cn('h-9 w-full text-muted-foreground', !collapsed && 'justify-start gap-2.5')}
          onClick={toggleSidebar}
        >
          <Toggle aria-hidden />
          <span className={collapsed ? 'sr-only' : undefined}>
            {collapsed ? 'Expand sidebar' : 'Collapse'}
          </span>
        </Button>
      </div>
    </aside>
  );
}
