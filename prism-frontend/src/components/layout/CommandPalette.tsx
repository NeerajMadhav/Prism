/** PRISM FinOps — ⌘K command palette. */

'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from '@/components/ui/command';
import { NAV_ITEMS, type NavTab } from '@/lib/constants/navigation';
import { ROUTES } from '@/lib/constants/routes';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import { useUiStore } from '@/lib/store/uiStore';

export function CommandPalette() {
  const router = useRouter();
  const open = useUiStore((s) => s.commandPaletteOpen);
  const openPalette = useUiStore((s) => s.openCommandPalette);
  const closePalette = useUiStore((s) => s.closeCommandPalette);
  const isAdmin = useIsAtLeast('admin');

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (open) closePalette();
        else openPalette();
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [closePalette, open, openPalette]);

  function go(href: string) {
    closePalette();
    router.push(href);
  }

  return (
    <CommandDialog open={open} onOpenChange={(next) => (next ? openPalette() : closePalette())}>
      <CommandInput placeholder="Search pages and actions…" />
      <CommandList>
        <CommandEmpty>No results found</CommandEmpty>
        <CommandGroup heading="Pages">
          {NAV_ITEMS.flatMap((item) =>
            (item.tabs ?? [item])
              .filter((page: NavTab) => isAdmin || !page.adminOnly)
              .map(({ href, label, keywords = [] }: NavTab) => (
                <CommandItem
                  key={href}
                  keywords={[item.label, ...keywords]}
                  onSelect={() => go(href)}
                >
                  <item.icon aria-hidden />
                  {label}
                  {label === item.label ? null : (
                    <CommandShortcut className="tracking-normal">{item.label}</CommandShortcut>
                  )}
                </CommandItem>
              )),
          )}
        </CommandGroup>
        {isAdmin ? (
          <CommandGroup heading="Actions">
            <CommandItem onSelect={() => go(ROUTES.accountsConnect)}>Add a connection</CommandItem>
            <CommandItem onSelect={() => go(ROUTES.settingsTeam)}>Invite someone</CommandItem>
          </CommandGroup>
        ) : null}
      </CommandList>
    </CommandDialog>
  );
}
