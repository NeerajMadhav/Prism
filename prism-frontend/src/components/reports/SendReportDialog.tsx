/** PRISM FinOps — email one stored report now. */

'use client';

import { useState } from 'react';

import { EmailListInput } from '@/components/common/EmailListInput';
import { MailNotConfigured } from '@/components/reports/ReportSchedule';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { useSendReport } from '@/lib/hooks/useReports';
import { formatMonth } from '@/lib/utils/dates';
import type { ReportConfig } from '@/types/reports';

interface SendReportDialogProps {
  orgId: string;
  month: string;
  config: ReportConfig;
  onClose: () => void;
}

export function SendReportDialog({ orgId, month, config, onClose }: SendReportDialogProps) {
  const send = useSendReport(orgId);
  const [recipients, setRecipients] = useState(config.recipient_emails);

  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Email the {formatMonth(month)} report</DialogTitle>
          <DialogDescription>
            The report is the email itself, with a PDF copy attached.
          </DialogDescription>
        </DialogHeader>
        {config.email_configured ? null : <MailNotConfigured />}
        <EmailListInput
          id="send-recipients"
          label="Send to"
          value={recipients}
          onChange={setRecipients}
        />
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={!config.email_configured || recipients.length === 0 || send.isPending}
            onClick={() => send.mutate({ month, recipients }, { onSuccess: onClose })}
          >
            {send.isPending ? 'Sending…' : 'Send'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
