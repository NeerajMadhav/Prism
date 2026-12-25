/** PRISM FinOps — people in the workspace, their roles, and open invitations. */

'use client';

import { useState, type FormEvent } from 'react';

import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CopyBlock } from '@/components/common/CopyBlock';
import { Field } from '@/components/common/Field';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { SelectMenu, type SelectOption } from '@/components/common/SelectMenu';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ROLE_LABELS } from '@/lib/constants/roles';
import { useOrg } from '@/lib/hooks/useOrg';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import {
  useChangeMemberRole,
  useInvites,
  useRemoveMember,
  useRevokeInvite,
  useSendInvite,
  useTeam,
} from '@/lib/hooks/useTeam';
import { useAuthStore } from '@/lib/store/authStore';
import { formatRelative } from '@/lib/utils/dates';
import type { Role } from '@/types/api';
import type { Invite, TeamMember } from '@/types/team';

const ROLE_OPTIONS: SelectOption<Role>[] = [
  { value: 'viewer', label: ROLE_LABELS.viewer },
  { value: 'editor', label: ROLE_LABELS.editor },
  { value: 'admin', label: ROLE_LABELS.admin },
];
const ROLE_HELP: Partial<Record<Role, string>> = {
  viewer: 'Sees everything, changes nothing.',
  editor: 'Can also set budgets, assign spend and handle alerts.',
  admin: 'Can also connect clouds, manage people and send reports.',
};

export default function TeamPage() {
  const orgId = useOrg()?.id ?? '';
  const myId = useAuthStore((s) => s.user?.id);
  const isAdmin = useIsAtLeast('admin');
  const team = useTeam(orgId);
  const invites = useInvites(orgId, isAdmin);
  const invite = useSendInvite(orgId);
  const revoke = useRevokeInvite(orgId);
  const changeRole = useChangeMemberRole(orgId);
  const removeMember = useRemoveMember(orgId);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('viewer');
  const [removing, setRemoving] = useState<TeamMember | null>(null);
  const [revoking, setRevoking] = useState<Invite | null>(null);

  function submit(event: FormEvent) {
    event.preventDefault();
    invite.mutate({ email: email.trim(), role }, { onSuccess: () => setEmail('') });
  }

  return (
    <>
      <PageHeader title="Team" description="Who can see this workspace and what they can do." />
      <div className="space-y-6">
        {isAdmin ? (
          <Panel title="Invite someone">
            <form onSubmit={submit} className="flex flex-wrap items-start gap-3">
              <div className="min-w-0 flex-1 basis-64">
                <Field id="invite-email" label="Email">
                  <Input
                    id="invite-email"
                    type="email"
                    required
                    placeholder="name@company.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </Field>
              </div>
              <Field id="invite-role" label="Access" help={ROLE_HELP[role]}>
                <SelectMenu
                  id="invite-role"
                  label="Access"
                  value={role}
                  options={ROLE_OPTIONS}
                  onChange={setRole}
                />
              </Field>
              <Button type="submit" className="mt-5" disabled={invite.isPending || !email.trim()}>
                {invite.isPending ? 'Inviting…' : 'Invite'}
              </Button>
            </form>
            {invite.data?.invite_url ? (
              <CopyBlock
                className="mt-4"
                label="Invitation link"
                help="The email could not be sent. Give this link to the person yourself; it works once."
                value={invite.data.invite_url}
              />
            ) : null}
          </Panel>
        ) : null}
        <Panel title="Members" flush>
          <QueryView query={team} skeleton="table">
            {(data) => (
              <ul className="divide-y">
                {data.items.map((member) => {
                  const locked = !isAdmin || member.user_id === myId || member.role === 'owner';
                  return (
                    <li
                      key={member.id}
                      className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">
                          {member.name}
                          {member.user_id === myId ? (
                            <span className="font-normal text-muted-foreground"> (you)</span>
                          ) : null}
                        </p>
                        <p className="truncate text-sm text-muted-foreground">{member.email}</p>
                      </div>
                      {locked ? (
                        <span className="text-sm text-muted-foreground">
                          {ROLE_LABELS[member.role]}
                        </span>
                      ) : (
                        <div className="flex gap-2">
                          <SelectMenu
                            label={`Access of ${member.name}`}
                            value={member.role}
                            options={ROLE_OPTIONS}
                            disabled={changeRole.isPending}
                            onChange={(next) =>
                              next === member.role
                                ? undefined
                                : changeRole.mutate({ memberId: member.id, role: next })
                            }
                          />
                          <Button variant="ghost" onClick={() => setRemoving(member)}>
                            Remove
                          </Button>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </QueryView>
        </Panel>
        {invites.data?.length ? (
          <Panel title="Open invitations" flush>
            <ul className="divide-y">
              {invites.data.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{item.email}</p>
                    <p className="text-sm text-muted-foreground">
                      {ROLE_LABELS[item.role]} ·{' '}
                      {item.expired ? 'Expired' : `Expires ${formatRelative(item.expires_at)}`}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={invite.isPending}
                      onClick={() => invite.mutate({ inviteId: item.id })}
                    >
                      New link
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setRevoking(item)}
                    >
                      Cancel invitation
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        ) : null}
      </div>
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => (open ? undefined : setRemoving(null))}
        title={`Remove ${removing?.name}?`}
        description="They lose access to this workspace. You can invite them again."
        confirmLabel="Remove"
        destructive
        loading={removeMember.isPending}
        onConfirm={() => {
          if (removing) removeMember.mutate(removing.id, { onSuccess: () => setRemoving(null) });
        }}
      />
      <ConfirmDialog
        open={revoking !== null}
        onOpenChange={(open) => (open ? undefined : setRevoking(null))}
        title={`Cancel the invitation for ${revoking?.email}?`}
        description="The link they got stops working. You can invite them again."
        confirmLabel="Cancel invitation"
        cancelLabel="Keep it"
        destructive
        loading={revoke.isPending}
        onConfirm={() => {
          if (revoking) revoke.mutate(revoking.id, { onSuccess: () => setRevoking(null) });
        }}
      />
    </>
  );
}
