/** PRISM FinOps — what an admin can do with one connection: sync, test, edit, delete. */

'use client';

import { useState } from 'react';

import { ConnectionDialog } from '@/components/accounts/ConnectionDialog';
import { PermissionResult } from '@/components/accounts/PermissionResult';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { ErrorState } from '@/components/common/ErrorState';
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import {
  isSyncing,
  useRemoveAccount,
  useTestConnection,
  useTriggerSync,
} from '@/lib/hooks/useAccounts';
import type { CloudAccount } from '@/types/accounts';

interface AccountActionsProps {
  orgId: string;
  account: CloudAccount;
  onDeleted?: () => void;
}

export function AccountActions({ orgId, account, onDeleted }: AccountActionsProps) {
  const sync = useTriggerSync(orgId);
  const test = useTestConnection(orgId);
  const remove = useRemoveAccount(orgId);
  const [open, setOpen] = useState<'test' | 'edit' | 'delete' | null>(null);
  const close = () => setOpen(null);

  function runTest() {
    setOpen('test');
    test.mutate(account.id);
  }

  return (
    <div className="flex flex-wrap gap-2">
      <Button
        size="sm"
        variant="outline"
        disabled={sync.isPending || isSyncing(account.last_sync_status)}
        onClick={() => sync.mutate(account.id)}
      >
        Sync
      </Button>
      <Button size="sm" variant="outline" disabled={test.isPending} onClick={runTest}>
        Test
      </Button>
      <Button size="sm" variant="outline" onClick={() => setOpen('edit')}>
        Edit
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setOpen('delete')}>
        Delete
      </Button>

      {open === 'edit' ? (
        <ConnectionDialog orgId={orgId} account={account} onClose={close} />
      ) : null}
      <Dialog open={open === 'test'} onOpenChange={(next) => (next ? undefined : close())}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Connection test</DialogTitle>
            <DialogDescription>{account.name}</DialogDescription>
          </DialogHeader>
          {test.isPending ? <LoadingSkeleton variant="table" /> : null}
          {test.isError ? <ErrorState error={test.error} retry={runTest} /> : null}
          {test.data ? (
            <PermissionResult result={test.data} failedTitle="The connection does not work" />
          ) : null}
          <DialogFooter>
            <Button variant="outline" onClick={close}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <ConfirmDialog
        open={open === 'delete'}
        onOpenChange={(next) => (next ? undefined : close())}
        title={`Delete ${account.name}?`}
        description="Syncing stops and its credentials are erased. Costs already read are kept. To undo this, add the connection again."
        confirmLabel="Delete"
        destructive
        loading={remove.isPending}
        onConfirm={() =>
          remove.mutate(account.id, {
            onSuccess: () => {
              close();
              onDeleted?.();
            },
          })
        }
      />
    </div>
  );
}
