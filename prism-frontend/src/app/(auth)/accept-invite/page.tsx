/** PRISM FinOps — join a workspace from an invitation link. */

'use client';

import { useMutation, useQuery } from '@tanstack/react-query';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent } from 'react';

import { AuthSplitLayout } from '@/components/auth/AuthSplitLayout';
import { SsoButtons } from '@/components/auth/SsoButtons';
import { Field } from '@/components/common/Field';
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { acceptInvite, getInviteDetails } from '@/lib/api/team';
import { ROLE_LABELS } from '@/lib/constants/roles';
import { ROUTES } from '@/lib/constants/routes';
import { useLogin, useSignInProviders, useSwitchOrg } from '@/lib/hooks/useAuth';
import { useAuthStore } from '@/lib/store/authStore';
import { extractErrorMessage } from '@/lib/utils/errors';
import { passwordSchema } from '@/lib/validation/password';

function ErrorNote({ children }: { children: string }) {
  return (
    <Alert variant="destructive">
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

function AcceptInvite() {
  const params = useSearchParams();
  const router = useRouter();
  const token = params.get('token') ?? '';
  const orgId = params.get('org_id') ?? '';
  const signedInAs = useAuthStore((s) => s.user?.email);
  const login = useLogin();
  const options = useSignInProviders().data;
  const switchOrg = useSwitchOrg();
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [passwordError, setPasswordError] = useState<string>();

  const details = useQuery({
    queryKey: ['prism', 'invite', orgId, token],
    queryFn: () => getInviteDetails(orgId, token),
    enabled: Boolean(orgId && token),
    retry: false,
    // An accepted invite no longer exists; asking again would show an error after success.
    staleTime: Infinity,
  });
  const accept = useMutation({
    mutationFn: () =>
      acceptInvite({
        token,
        org_id: orgId,
        ...(details.data?.has_account ? {} : { name: name.trim(), password }),
      }),
    onSuccess: () => {
      const invited = details.data;
      if (!invited) return;
      if (!invited.has_account) login.mutate({ email: invited.email, password });
      else if (signedInAs === invited.email) switchOrg.mutate(orgId);
      else router.replace(`${ROUTES.login}?joined=1`);
    },
  });

  if (!token || !orgId) return <ErrorNote>This invitation link is incomplete.</ErrorNote>;
  if (details.isError) return <ErrorNote>{extractErrorMessage(details.error)}</ErrorNote>;
  if (!details.data) return <LoadingSkeleton />;

  const invited = details.data;
  if (!invited.has_account && options?.password === false) {
    // Signing in with the invited address accepts the invitation on the server.
    return (
      <div className="space-y-4">
        <p className="text-sm">
          Join <strong>{invited.org_name}</strong> by signing in as{' '}
          <strong className="break-words">{invited.email}</strong>.
        </p>
        <SsoButtons />
      </div>
    );
  }
  const busy = accept.isPending || login.isPending || switchOrg.isPending;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!invited.has_account) {
      const result = passwordSchema.safeParse(password);
      setPasswordError(result.success ? undefined : result.error.issues[0]?.message);
      if (!result.success) return;
    }
    accept.mutate();
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <p className="text-sm">
        Join <strong>{invited.org_name}</strong> as {ROLE_LABELS[invited.role]} with{' '}
        <strong className="break-words">{invited.email}</strong>.
      </p>
      {invited.has_account ? null : (
        <>
          <Field id="name" label="Your name">
            <Input
              id="name"
              autoComplete="name"
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field
            id="password"
            label="Choose a password"
            error={passwordError}
            help="At least 8 characters with an uppercase letter, a number and a symbol."
          >
            <Input
              id="password"
              type="password"
              autoComplete="new-password"
              aria-invalid={Boolean(passwordError)}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
        </>
      )}
      {accept.isError ? <ErrorNote>{extractErrorMessage(accept.error)}</ErrorNote> : null}
      <Button
        type="submit"
        className="w-full"
        disabled={busy || accept.isSuccess || (!invited.has_account && !name.trim())}
      >
        {busy ? 'Joining…' : 'Join workspace'}
      </Button>
    </form>
  );
}

export default function AcceptInvitePage() {
  return (
    <AuthSplitLayout title="You’re invited">
      <Suspense fallback={<LoadingSkeleton />}>
        <AcceptInvite />
      </Suspense>
    </AuthSplitLayout>
  );
}
