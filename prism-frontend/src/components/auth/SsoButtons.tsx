/** PRISM FinOps — single sign-on buttons, only for providers the server has set up. */

'use client';

import { Button } from '@/components/ui/button';
import { ssoStartUrl } from '@/lib/api/auth';
import { useSignInProviders } from '@/lib/hooks/useAuth';

export function SsoButtons() {
  const { data } = useSignInProviders();
  const options = [
    { key: 'microsoft' as const, label: 'Microsoft', shown: data?.microsoft },
    { key: 'google' as const, label: 'Google', shown: data?.google },
    { key: 'oidc' as const, label: data?.oidc_name ?? 'SSO', shown: data?.oidc },
  ].filter((option) => option.shown);
  if (options.length === 0) return null;
  return (
    <div className={data?.password ? 'mt-5 space-y-2 border-t pt-5' : 'space-y-2'}>
      {options.map((option) => (
        <Button
          key={option.key}
          variant={data?.password ? 'outline' : 'default'}
          className="w-full"
          onClick={() => window.location.assign(ssoStartUrl(option.key))}
        >
          Continue with {option.label}
        </Button>
      ))}
    </div>
  );
}
