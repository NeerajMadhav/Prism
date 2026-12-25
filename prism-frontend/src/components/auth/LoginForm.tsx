/** PRISM FinOps — email/password login form. */

'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { SsoButtons } from '@/components/auth/SsoButtons';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ROUTES } from '@/lib/constants/routes';
import { useLogin, useSignInProviders } from '@/lib/hooks/useAuth';
import { extractErrorMessage } from '@/lib/utils/errors';

const schema = z.object({
  email: z.string().email('Enter a valid email'),
  password: z.string().min(1, 'Enter your password'),
});

type FormValues = z.infer<typeof schema>;

/** Messages for `?error=`, set by the server when single sign-on fails. */
const SSO_ERRORS: Record<string, string> = {
  oauth_state: 'The sign-in took too long or was opened twice. Please try again.',
  oauth_email_untrusted:
    'The sign-in service did not confirm that this email address is yours. Ask your admin for help.',
  oauth_cancelled: 'Sign-in was cancelled.',
  oauth_not_configured: 'This sign-in option is not set up on the server.',
  sso_domain: 'Your email domain is not allowed here. Use your work account.',
  sso_no_access: 'You do not have access yet. Ask an admin to invite you, then sign in again.',
  email_unverified: 'Verify your email first. The link is in the message we sent you.',
};
const NOTICES: Record<string, string> = {
  verified: 'Your email is verified. You can sign in now.',
  reset: 'Your password is changed. Sign in with the new one.',
  joined: 'You joined the workspace. Sign in to open it.',
};

export function LoginForm() {
  const params = useSearchParams();
  const ssoError = params.get('error') ?? (params.has('oauth_error') ? 'oauth_failed' : null);
  const notice = Object.keys(NOTICES).find((key) => params.has(key));
  const login = useLogin();
  const options = useSignInProviders().data;
  // Shown until the server says otherwise, so a slow answer never hides the form.
  const showPassword = options?.password ?? true;
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  return (
    <form
      className="space-y-4"
      onSubmit={handleSubmit((values) => login.mutate(values))}
      noValidate
    >
      {login.isError || ssoError ? (
        <Alert variant="destructive">
          <AlertDescription>
            {login.isError
              ? extractErrorMessage(login.error)
              : (SSO_ERRORS[ssoError ?? ''] ?? 'Single sign-on did not work. Please try again.')}
          </AlertDescription>
        </Alert>
      ) : notice ? (
        <Alert role="status">
          <AlertDescription>{NOTICES[notice]}</AlertDescription>
        </Alert>
      ) : null}
      {showPassword ? (
        <>
          <div className="space-y-2">
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" autoComplete="email" {...register('email')} />
            {errors.email ? (
              <p className="text-sm text-destructive">{errors.email.message}</p>
            ) : null}
          </div>
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <Label htmlFor="password">Password</Label>
              <Link href={ROUTES.forgotPassword} className="text-xs text-primary hover:underline">
                Forgot password?
              </Link>
            </div>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              {...register('password')}
            />
            {errors.password ? (
              <p className="text-sm text-destructive">{errors.password.message}</p>
            ) : null}
          </div>
          <Button type="submit" className="w-full" disabled={login.isPending}>
            {login.isPending ? 'Signing in…' : 'Sign in'}
          </Button>
        </>
      ) : null}
      <SsoButtons />
      {options?.signup === false ? null : (
        <p className="text-center text-sm text-muted-foreground">
          New here?{' '}
          <Link href={ROUTES.signup} className="text-primary hover:underline">
            Create a workspace
          </Link>
        </p>
      )}
    </form>
  );
}
