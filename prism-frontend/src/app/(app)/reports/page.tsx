/** PRISM FinOps — monthly reports: read, download as HTML or PDF, email, schedule. */

'use client';

import { CalendarClock, Download, ImageUp, Mail } from 'lucide-react';
import { useState } from 'react';

import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { RoleGate } from '@/components/common/RoleGate';
import { SelectMenu } from '@/components/common/SelectMenu';
import { BrandingDialog } from '@/components/reports/BrandingDialog';
import { ReportScheduleDialog } from '@/components/reports/ReportSchedule';
import { SendReportDialog } from '@/components/reports/SendReportDialog';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { useOrg } from '@/lib/hooks/useOrg';
import {
  useBranding,
  useDownloadReport,
  useGenerateReport,
  useReportArchive,
  useReportHtml,
  useReports,
} from '@/lib/hooks/useReports';
import { cn } from '@/lib/utils';
import { formatUsd } from '@/lib/utils/currency';
import { currentMonth, formatDate, formatMonth, shiftMonth } from '@/lib/utils/dates';
import type { ReportConfig } from '@/types/reports';

function scheduleText(config: ReportConfig): string {
  if (!config.is_active) return 'Monthly emailing is off.';
  const count = config.recipient_emails.length;
  const people = `${count} ${count === 1 ? 'person' : 'people'}`;
  const next = config.next_send ? ` Next: ${formatDate(config.next_send, 'UTC', 'MMMM d')}.` : '';
  return `Emailed to ${people} on day ${config.send_day} of each month.${next}`;
}

export default function ReportsPage() {
  const orgId = useOrg()?.id ?? '';
  const config = useReports(orgId);
  const branding = useBranding(orgId);
  const archive = useReportArchive(orgId);
  const download = useDownloadReport(orgId);
  const generate = useGenerateReport(orgId);
  const thisMonth = currentMonth();
  const [picked, setPicked] = useState<string | null>(null);
  const [dialog, setDialog] = useState<'branding' | 'schedule' | 'send' | null>(null);

  const stored = archive.data ?? [];
  // Open on the newest finished month: that is the report people come for.
  const month = picked ?? stored[0]?.month ?? thisMonth;
  const report = stored.find((item) => item.month === month);
  const ref = { month, archived: Boolean(report) };
  const html = useReportHtml(archive.isSuccess ? orgId : '', ref);
  const missing = Array.from({ length: 12 }, (_, i) => shiftMonth(thisMonth, -1 - i))
    .filter((item) => !stored.some((s) => s.month === item))
    .map((item) => ({ value: item, label: formatMonth(item) }));
  const items = [
    { month: thisMonth, note: 'So far, updates with every sync' },
    ...stored.map((item) => ({
      month: item.month,
      note: `${formatUsd(item.total_usd)}${item.emailed_at ? ' · Emailed' : ''}`,
    })),
  ];

  return (
    <>
      <PageHeader
        title="Reports"
        description={config.data ? scheduleText(config.data) : 'One report per month.'}
        actions={
          <RoleGate minRole="admin">
            <Button
              variant="outline"
              disabled={!branding.data}
              onClick={() => setDialog('branding')}
            >
              <ImageUp aria-hidden />
              Branding
            </Button>
            <Button
              variant="outline"
              disabled={!config.data}
              onClick={() => setDialog('schedule')}
            >
              <CalendarClock aria-hidden />
              Schedule
            </Button>
          </RoleGate>
        }
      />
      {config.data?.last_error ? (
        <Alert variant="destructive" className="mb-6">
          <AlertTitle>The last report email was not sent</AlertTitle>
          <AlertDescription>{config.data.last_error}</AlertDescription>
        </Alert>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <div className="space-y-3">
          <QueryView query={archive} skeleton="table">
            {() => (
              <Panel flush>
                <ul className="max-h-60 divide-y overflow-y-auto lg:max-h-[70vh]">
                  {items.map((item) => (
                    <li key={item.month}>
                      <button
                        type="button"
                        aria-pressed={item.month === month}
                        onClick={() => setPicked(item.month)}
                        className={cn(
                          'w-full px-4 py-3 text-left outline-none focus-visible:bg-muted',
                          item.month === month ? 'bg-accent' : 'hover:bg-muted',
                        )}
                      >
                        <span className="block text-sm font-medium">{formatMonth(item.month)}</span>
                        <span className="block text-xs text-muted-foreground">{item.note}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </Panel>
            )}
          </QueryView>
          {archive.data && missing.length > 0 ? (
            <RoleGate minRole="admin">
              <SelectMenu
                label="Create the report of an earlier month"
                value={null}
                options={missing}
                placeholder={generate.isPending ? 'Creating…' : 'Create an earlier month'}
                disabled={generate.isPending}
                className="w-full"
                onChange={(next) =>
                  generate.mutate(next, { onSuccess: () => setPicked(next) })
                }
              />
            </RoleGate>
          ) : null}
        </div>
        <Panel
          title={formatMonth(month)}
          description={
            report?.emailed_at
              ? `Emailed ${formatDate(report.emailed_at, 'UTC', 'MMMM d')} to ${report.emailed_to?.join(', ')}`
              : report
                ? 'Stored, not emailed yet'
                : 'Month in progress'
          }
          actions={
            <div className="flex flex-wrap gap-2">
              {(['html', 'pdf'] as const).map((format) => (
                <Button
                  key={format}
                  variant="outline"
                  disabled={download.isPending || !html.data}
                  onClick={() => download.mutate({ ref, format })}
                >
                  <Download aria-hidden />
                  {download.isPending && download.variables.format === format
                    ? 'Preparing…'
                    : format.toUpperCase()}
                </Button>
              ))}
              {report ? (
                <RoleGate minRole="admin">
                  <Button disabled={!config.data} onClick={() => setDialog('send')}>
                    <Mail aria-hidden />
                    Email
                  </Button>
                </RoleGate>
              ) : null}
            </div>
          }
          flush
        >
          <QueryView query={html} skeleton="chart">
            {(data) => (
              // An empty sandbox: the document may show, but not run scripts or navigate.
              <iframe
                title={`Report for ${formatMonth(month)}`}
                srcDoc={data}
                sandbox=""
                className="h-[75vh] w-full rounded-b-xl bg-white"
              />
            )}
          </QueryView>
        </Panel>
      </div>
      {dialog === 'branding' && branding.data ? (
        <BrandingDialog
          orgId={orgId}
          branding={branding.data}
          onClose={() => setDialog(null)}
        />
      ) : null}
      {dialog === 'schedule' && config.data ? (
        <ReportScheduleDialog
          orgId={orgId}
          config={config.data}
          onClose={() => setDialog(null)}
        />
      ) : null}
      {dialog === 'send' && config.data ? (
        <SendReportDialog
          orgId={orgId}
          month={month}
          config={config.data}
          onClose={() => setDialog(null)}
        />
      ) : null}
    </>
  );
}
