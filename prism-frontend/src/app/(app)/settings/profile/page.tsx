/** PRISM FinOps — your own name and password. */

'use client';

import { useState, type FormEvent } from 'react';

import { Field } from '@/components/common/Field';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { useChangePassword, useUpdateMe } from '@/lib/hooks/useAuth';
import { useAuthStore } from '@/lib/store/authStore';
import { passwordSchema } from '@/lib/validation/password';

export default function ProfilePage() {
  const user = useAuthStore((s) => s.user);
  const updateMe = useUpdateMe();
  const changePassword = useChangePassword();
  const [name, setName] = useState(user?.name ?? '');
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [error, setError] = useState<string>();

  function saveName(event: FormEvent) {
    event.preventDefault();
    updateMe.mutate({ name: name.trim() });
  }

  function savePassword(event: FormEvent) {
    event.preventDefault();
    const result = passwordSchema.safeParse(next);
    setError(result.success ? undefined : result.error.issues[0]?.message);
    if (result.success) changePassword.mutate({ current_password: current, new_password: next });
  }

  return (
    <>
      <PageHeader title="Profile" description={user?.email} />
      <div className="space-y-6">
        <Panel title="Name">
          <form onSubmit={saveName} className="flex max-w-xl gap-2">
            <Input
              aria-label="Name"
              autoComplete="name"
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <Button
              type="submit"
              disabled={!name.trim() || name.trim() === user?.name || updateMe.isPending}
            >
              Save
            </Button>
          </form>
        </Panel>
        <Panel title="Password" description="Changing it signs you out on every device.">
          <form onSubmit={savePassword} className="max-w-xl space-y-4">
            <Field id="current-password" label="Current password">
              <Input
                id="current-password"
                type="password"
                autoComplete="current-password"
                value={current}
                onChange={(e) => setCurrent(e.target.value)}
              />
            </Field>
            <Field
              id="new-password"
              label="New password"
              error={error}
              help="At least 8 characters with an uppercase letter, a number and a symbol."
            >
              <Input
                id="new-password"
                type="password"
                autoComplete="new-password"
                aria-invalid={Boolean(error)}
                value={next}
                onChange={(e) => setNext(e.target.value)}
              />
            </Field>
            <Button type="submit" disabled={!current || !next || changePassword.isPending}>
              Change password
            </Button>
          </form>
        </Panel>
      </div>
    </>
  );
}
