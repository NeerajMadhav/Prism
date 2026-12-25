/** PRISM FinOps — who gets the monthly report, when, and what it contains. */

'use client';

import { AlertTriangle } from 'lucide-react';
import { useState } from 'react';

import { EmailListInput } from '@/components/common/EmailListInput';
import { Field } from '@/components/common/Field';
import { SelectMenu } from '@/components/common/SelectMenu';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { useUpdateReports } from '@/lib/hooks/useReports';
import type { ReportConfig } from '@/types/reports';

const DAYS = Array.from({ length: 28 }, (_, i) => ({
  value: String(i + 1),
  label: `Day ${i + 1}`,
}));
const SECTIONS = [
  { key: 'include_recommendations', label: 'Savings recommendations' },
  { key: 'include_finops_scorecard', label: 'Scorecard' },
  { key: 'include_commitments', label: 'Commitments' },
  { key: 'include_unit_economics', label: 'Unit economics' },
] as const;

export function MailNotConfigured() {
  return (
    <Alert>
      <AlertTriangle className="text-warning" aria-hidden />
      <AlertTitle>Email is not set up on this server</AlertTitle>
      <AlertDescription>
        Reports are still created and can be downloaded. To send them, whoever runs PRISM must add
        the mail settings.
      </AlertDescription>
    </Alert>
  );
}

interface ReportScheduleDialogProps {
  orgId: string;
  config: ReportConfig;
  onClose: () => void;
}

export function ReportScheduleDialog({ orgId, config, onClose }: ReportScheduleDialogProps) {
  const update = useUpdateReports(orgId);
  const [draft, setDraft] = useState({
    is_active: config.is_active,
    recipient_emails: config.recipient_emails,
    send_day: config.send_day,
    include_recommendations: config.include_recommendations,
    include_finops_scorecard: config.include_finops_scorecard,
    include_commitments: config.include_commitments,
    include_unit_economics: config.include_unit_economics,
  });
  const noRecipients = draft.is_active && draft.recipient_emails.length === 0;

  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Monthly report schedule</DialogTitle>
          <DialogDescription>
            Each month’s report is stored here when the month ends, even with emailing off.
          </DialogDescription>
        </DialogHeader>
        {config.email_configured ? null : <MailNotConfigured />}
        <div className="flex items-center justify-between gap-4">
          <Label htmlFor="report-active">Email it every month</Label>
          <Switch
            id="report-active"
            checked={draft.is_active}
            onCheckedChange={(is_active) => setDraft({ ...draft, is_active })}
          />
        </div>
        <EmailListInput
          id="report-recipients"
          label="Send to"
          value={draft.recipient_emails}
          onChange={(recipient_emails) => setDraft({ ...draft, recipient_emails })}
        />
        <Field
          id="report-day"
          label="Send on"
          help="Of the following month. If a provider is still sending last month’s costs, PRISM waits for it, until day 7 at the latest."
        >
          <SelectMenu
            id="report-day"
            label="Send on"
            value={String(draft.send_day)}
            options={DAYS}
            onChange={(day) => setDraft({ ...draft, send_day: Number(day) })}
          />
        </Field>
        <fieldset className="space-y-2.5">
          <legend className="mb-2 text-sm font-medium">Also include</legend>
          {SECTIONS.map(({ key, label }) => (
            <div key={key} className="flex items-center gap-2">
              <Checkbox
                id={`report-${key}`}
                checked={draft[key]}
                onCheckedChange={(checked) => setDraft({ ...draft, [key]: checked === true })}
              />
              <Label htmlFor={`report-${key}`} className="font-normal">
                {label}
              </Label>
            </div>
          ))}
        </fieldset>
        <DialogFooter className="items-center">
          {noRecipients ? (
            <p className="mr-auto text-sm text-muted-foreground">Add at least one email.</p>
          ) : null}
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={noRecipients || update.isPending}
            onClick={() => update.mutate(draft, { onSuccess: onClose })}
          >
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
