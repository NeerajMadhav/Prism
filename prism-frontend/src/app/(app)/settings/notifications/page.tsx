/** PRISM FinOps — where alerts go and at which budget levels. */

'use client';

import { useState } from 'react';

import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { EmailListInput } from '@/components/common/EmailListInput';
import { Field } from '@/components/common/Field';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { MailboxPanel } from '@/components/settings/MailboxPanel';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useNotifications, useTestChannel, useUpdateNotifications } from '@/lib/hooks/useNotifications';
import { useOrg } from '@/lib/hooks/useOrg';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import type { NotificationSettings, ThresholdKey } from '@/types/notifications';

const THRESHOLDS: { key: ThresholdKey; label: string }[] = [
  { key: 'alert_threshold_75', label: '75%' },
  { key: 'alert_threshold_90', label: '90%' },
  { key: 'alert_threshold_100', label: '100%' },
  { key: 'alert_threshold_125', label: '125%' },
  { key: 'alert_threshold_150', label: '150%' },
];
const WEBHOOKS = [
  { channel: 'teams', key: 'teams_webhook_url', label: 'Microsoft Teams' },
  { channel: 'slack', key: 'slack_webhook_url', label: 'Slack' },
] as const;

interface ChannelProps {
  orgId: string;
  settings: NotificationSettings;
  readOnly: boolean;
}

function WebhookField({
  orgId,
  settings,
  readOnly,
  webhook,
}: ChannelProps & { webhook: (typeof WEBHOOKS)[number] }) {
  const update = useUpdateNotifications(orgId);
  const test = useTestChannel(orgId);
  const [url, setUrl] = useState('');
  const [confirming, setConfirming] = useState(false);
  const isSet = Boolean(settings[webhook.key]);
  const id = `webhook-${webhook.channel}`;

  return (
    <Field
      id={id}
      label={webhook.label}
      help={isSet ? 'Connected. The address is hidden because it works like a password.' : undefined}
    >
      {readOnly ? (
        <p className="text-sm text-muted-foreground">{isSet ? 'Connected' : 'Not connected'}</p>
      ) : isSet ? (
        <div className="flex gap-2">
          <Button
            variant="outline"
            disabled={test.isPending}
            onClick={() => test.mutate(webhook.channel)}
          >
            Send test
          </Button>
          <Button
            variant="ghost"
            disabled={update.isPending}
            onClick={() => setConfirming(true)}
          >
            Disconnect
          </Button>
          <ConfirmDialog
            open={confirming}
            onOpenChange={setConfirming}
            title={`Disconnect ${webhook.label}?`}
            description="Alerts stop there. To connect it again you need the webhook address."
            confirmLabel="Disconnect"
            destructive
            loading={update.isPending}
            onConfirm={() =>
              update.mutate({ [webhook.key]: '' }, { onSuccess: () => setConfirming(false) })
            }
          />
        </div>
      ) : (
        <div className="flex gap-2">
          <Input
            id={id}
            type="url"
            autoComplete="off"
            placeholder="Incoming webhook address"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <Button
            variant="outline"
            disabled={!url.trim() || update.isPending}
            onClick={() =>
              update.mutate({ [webhook.key]: url.trim() }, { onSuccess: () => setUrl('') })
            }
          >
            Connect
          </Button>
        </div>
      )}
    </Field>
  );
}

function NotificationForm({ orgId, settings, readOnly }: ChannelProps) {
  const update = useUpdateNotifications(orgId);
  const test = useTestChannel(orgId);

  return (
    <div className="space-y-6">
      {readOnly ? null : <MailboxPanel orgId={orgId} />}
      <Panel
        title="Email alerts"
        description={
          settings.email_configured
            ? 'These people get every alert.'
            : 'Email is not set up, so alerts only show in PRISM and in chat.'
        }
      >
        <div className="max-w-xl space-y-4">
          <EmailListInput
            id="alert-emails"
            label="Send alerts to"
            value={settings.alert_emails}
            disabled={readOnly}
            onChange={(alert_emails) => update.mutate({ alert_emails })}
          />
          {readOnly ? null : (
            <Button
              variant="outline"
              disabled={
                test.isPending || !settings.email_configured || settings.alert_emails.length === 0
              }
              onClick={() => test.mutate('email')}
            >
              Send test email
            </Button>
          )}
        </div>
      </Panel>
      <Panel title="Chat">
        <div className="max-w-xl space-y-5">
          {WEBHOOKS.map((webhook) => (
            <WebhookField
              key={webhook.channel}
              orgId={orgId}
              settings={settings}
              readOnly={readOnly}
              webhook={webhook}
            />
          ))}
        </div>
      </Panel>
      <Panel title="Budget levels" description="Alert when this much of a budget is used.">
        <div className="flex flex-wrap gap-x-6 gap-y-3">
          {THRESHOLDS.map(({ key, label }) => (
            <div key={key} className="flex items-center gap-2">
              <Checkbox
                id={key}
                checked={settings[key]}
                disabled={readOnly || update.isPending}
                onCheckedChange={(checked) => update.mutate({ [key]: checked === true })}
              />
              <Label htmlFor={key} className="font-normal">
                {label}
              </Label>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}

export default function NotificationsPage() {
  const orgId = useOrg()?.id ?? '';
  const settings = useNotifications(orgId);
  const isAdmin = useIsAtLeast('admin');

  return (
    <>
      <PageHeader
        title="Notifications"
        description={isAdmin ? 'Changes are saved right away.' : 'Only admins can change these.'}
      />
      <QueryView query={settings} skeleton="chart">
        {(data) => <NotificationForm orgId={orgId} settings={data} readOnly={!isAdmin} />}
      </QueryView>
    </>
  );
}
