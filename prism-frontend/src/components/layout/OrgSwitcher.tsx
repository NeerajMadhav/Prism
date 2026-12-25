/** PRISM FinOps — current organization; a menu when the user belongs to several. */

'use client';

import { Check, ChevronsUpDown } from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { ROLE_LABELS } from '@/lib/constants/roles';
import { useMyOrgs, useSwitchOrg } from '@/lib/hooks/useAuth';
import { useOrg } from '@/lib/hooks/useOrg';

export function OrgSwitcher() {
  const org = useOrg();
  const orgs = useMyOrgs().data ?? [];
  const switchOrg = useSwitchOrg();

  if (orgs.length < 2) {
    return <p className="truncate text-sm font-semibold">{org?.name}</p>;
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={<Button variant="ghost" className="min-w-0 font-semibold" />}
        disabled={switchOrg.isPending}
        aria-label={`Organization: ${org?.name}. Switch organization`}
      >
        <span className="truncate">{org?.name}</span>
        <ChevronsUpDown className="text-muted-foreground" aria-hidden />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        {orgs.map((item) => (
          <DropdownMenuItem
            key={item.id}
            onClick={() => (item.id === org?.id ? undefined : switchOrg.mutate(item.id))}
          >
            <span className="min-w-0 flex-1">
              <span className="block truncate">{item.name}</span>
              <span className="text-xs text-muted-foreground">{ROLE_LABELS[item.role]}</span>
            </span>
            {item.id === org?.id ? <Check aria-label="Current" /> : null}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
