/** PRISM FinOps — how people can sign in. Read-only: these are server settings. */

'use client';

import { CheckCircle2, Circle } from 'lucide-react';

import { CopyBlock } from '@/components/common/CopyBlock';
import { EmptyState } from '@/components/common/EmptyState';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import { ROLE_LABELS } from '@/lib/constants/roles';
import { useSsoSetup } from '@/lib/hooks/useAdmin';
import { useIsAtLeast } from '@/lib/hooks/useRole';
import type { Role } from '@/types/api';
import type { SsoSetup } from '@/types/admin';

const PROVIDERS = {
  microsoft: {
    label: 'Microsoft',
    text: 'Work accounts from Microsoft Entra ID. Register an app, add this redirect address (type Web), then set MICROSOFT_CLIENT_ID, MICROSOFT_CLIENT_SECRET and MICROSOFT_TENANT_ID.',
  },
  google: {
    label: 'Google',
    text: 'Google Workspace accounts. Create an OAuth client, add this redirect address, then set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.',
  },
  oidc: {
    label: 'Okta, Auth0, Keycloak or another OpenID Connect provider',
    text: 'Create a web app there with this redirect address, then set OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET and OIDC_NAME.',
  },
} as const;

function Rules({ setup }: { setup: SsoSetup }) {
  const domains = setup.allowed_domains.join(', ');
  const rules = [
    ['Password sign-in', setup.password_login ? 'On' : 'Off'],
    ['New workspaces', setup.signup ? 'Anyone can create one' : 'By invitation only'],
    ['Email domains for single sign-on', domains || 'Any'],
    [
      'First single sign-on without an invite',
      setup.auto_join
        ? `Joins as ${ROLE_LABELS[setup.auto_join_role as Role] ?? setup.auto_join_role}`
        : setup.signup
          ? 'Gets an own workspace'
          : 'Refused',
    ],
  ];
  return (
    <dl className="divide-y text-sm">
      {rules.map(([name, value]) => (
        <div key={name} className="flex flex-wrap justify-between gap-x-6 gap-y-1 px-5 py-3">
          <dt className="text-muted-foreground">{name}</dt>
          <dd className="font-medium break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function SecurityPage() {
  const isAdmin = useIsAtLeast('admin');
  const setup = useSsoSetup(isAdmin);
  if (!isAdmin) return <EmptyState title="Admins only" message="Ask an admin about sign-in." />;
  return (
    <>
      <PageHeader
        title="Sign-in"
        description="Whoever runs the PRISM server changes these in its settings file."
      />
      <QueryView query={setup} skeleton="chart">
        {(data) => (
          <div className="space-y-6">
            <Panel title="Rules" flush>
              <Rules setup={data} />
            </Panel>
            <Panel title="Single sign-on">
              <ul className="space-y-6">
                {data.providers.map((provider) => {
                  const info = PROVIDERS[provider.key];
                  return (
                    <li key={provider.key} className="space-y-2">
                      <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                        {provider.enabled ? (
                          <CheckCircle2 className="size-4 text-success" aria-hidden />
                        ) : (
                          <Circle className="size-4 text-muted-foreground" aria-hidden />
                        )}
                        {info.label}
                        <span className="font-normal text-muted-foreground">
                          {provider.enabled ? 'On' : 'Not set up'}
                        </span>
                      </p>
                      {provider.enabled ? null : (
                        <p className="max-w-prose text-sm text-muted-foreground">{info.text}</p>
                      )}
                      <CopyBlock
                        label={`Redirect address for ${provider.key === 'oidc' ? data.oidc_name : info.label}`}
                        value={provider.redirect_uri}
                      />
                    </li>
                  );
                })}
              </ul>
            </Panel>
          </div>
        )}
      </QueryView>
    </>
  );
}
