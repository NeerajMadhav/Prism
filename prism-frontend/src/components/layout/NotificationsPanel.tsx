/** PRISM FinOps — active alerts slide-over panel. */

'use client';

import Link from 'next/link';
import { Bell } from 'lucide-react';

import { RoleGate } from '@/components/common/RoleGate';
import { SeverityBadge } from '@/components/common/SeverityBadge';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet';
import { ROUTES } from '@/lib/constants/routes';
import { useAcknowledge, useAlerts, useAlertsCount } from '@/lib/hooks/useAlerts';
import { useOrg } from '@/lib/hooks/useOrg';
import { formatRelative } from '@/lib/utils/dates';

/** Bell trigger + sheet listing recent active alerts. */
export function NotificationsPanel() {
  const org = useOrg();
  const orgId = org?.id ?? '';
  const { data: countData } = useAlertsCount(orgId);
  const activeCount = countData?.active ?? 0;
  const { data, isLoading } = useAlerts(orgId, { status: 'active', size: 10 });
  const acknowledge = useAcknowledge(orgId);

  return (
    <Sheet>
      <SheetTrigger
        render={
          <Button variant="ghost" size="icon-lg" className="relative" aria-label={`Alerts, ${activeCount} active`}>
            <Bell className="size-4" />
            {activeCount > 0 ? (
              <span className="absolute top-0.5 right-0.5 rounded-full bg-destructive px-1 text-[10px] leading-4 font-semibold text-white dark:text-black">
                {activeCount > 99 ? '99+' : activeCount}
              </span>
            ) : null}
          </Button>
        }
      />
      <SheetContent side="right" className="w-full sm:max-w-md">
        <SheetHeader>
          <SheetTitle>Active alerts</SheetTitle>
          <SheetDescription>The newest alerts that nobody has acknowledged.</SheetDescription>
        </SheetHeader>
        <div className="flex-1 space-y-3 overflow-y-auto px-4">
          {isLoading ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : !data?.items.length ? (
            <p className="text-sm text-muted-foreground">No active alerts</p>
          ) : (
            data.items.map((alert) => (
              <div key={alert.id} className="space-y-2 rounded-lg border p-3 text-sm">
                <SeverityBadge severity={alert.severity} />
                <p>{alert.message}</p>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs text-muted-foreground">
                    {formatRelative(alert.triggered_at)}
                  </p>
                  <RoleGate minRole="editor">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={acknowledge.isPending}
                      onClick={() => acknowledge.mutate(alert.id)}
                    >
                      Acknowledge
                    </Button>
                  </RoleGate>
                </div>
              </div>
            ))
          )}
        </div>
        <div className="border-t p-4">
          <SheetClose nativeButton={false} render={<Button variant="outline" className="w-full" render={<Link href={ROUTES.alerts} />} />}>
            View all alerts
          </SheetClose>
        </div>
      </SheetContent>
    </Sheet>
  );
}
