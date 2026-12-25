/** PRISM FinOps — app header: mobile menu, search, live status, alerts, account. */

'use client';

import { Menu, Search } from 'lucide-react';
import { useState } from 'react';

import { BrandMark } from '@/components/layout/BrandMark';
import { CommandPalette } from '@/components/layout/CommandPalette';
import { NotificationsPanel } from '@/components/layout/NotificationsPanel';
import { OrgSwitcher } from '@/components/layout/OrgSwitcher';
import { SidebarNav } from '@/components/layout/SidebarNav';
import { UserMenu } from '@/components/layout/UserMenu';
import { StatusDot } from '@/components/common/StatusDot';
import { Button } from '@/components/ui/button';
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from '@/components/ui/sheet';
import { useUiStore } from '@/lib/store/uiStore';
import { useWsStore } from '@/lib/store/wsStore';

export function TopBar() {
  const openCommandPalette = useUiStore((s) => s.openCommandPalette);
  const connected = useWsStore((s) => s.connected);
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b bg-card px-3 md:px-6">
      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetTrigger
          render={<Button variant="ghost" size="icon-lg" className="lg:hidden" aria-label="Menu" />}
        >
          <Menu />
        </SheetTrigger>
        <SheetContent side="left" className="gap-0">
          <SheetTitle className="flex h-14 items-center px-5">
            <BrandMark />
          </SheetTitle>
          <SidebarNav onNavigate={() => setMenuOpen(false)} />
        </SheetContent>
      </Sheet>
      <OrgSwitcher />
      <div className="ml-auto flex items-center gap-2">
        <span
          className="hidden sm:block"
          title={connected ? 'Changes appear as they happen' : 'Live updates are reconnecting'}
        >
          <StatusDot
            tone={connected ? 'success' : 'muted'}
            label={connected ? 'Live' : 'Offline'}
          />
        </span>
        <Button
          variant="outline"
          className="hidden w-48 justify-start text-muted-foreground lg:flex"
          onClick={openCommandPalette}
        >
          <Search aria-hidden />
          Search
          <kbd className="ml-auto font-sans text-xs">Ctrl K</kbd>
        </Button>
        <NotificationsPanel />
        <UserMenu />
      </div>
      <CommandPalette />
    </header>
  );
}
