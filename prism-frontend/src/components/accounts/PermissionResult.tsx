/** PRISM FinOps — outcome of a connection test: which permissions work and which are missing. */

import { CheckCircle2, XCircle } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import type { ConnectionTest } from '@/types/accounts';

interface PermissionResultProps {
  result: ConnectionTest;
  /** Shown above the list when something is missing, for example "Not saved". */
  failedTitle: string;
}

export function PermissionResult({ result, failedTitle }: PermissionResultProps) {
  const missing = result.checks.filter((check) => !check.ok);
  const present = result.checks.filter((check) => check.ok);

  return (
    <div className="space-y-3">
      {result.ok ? (
        <Alert>
          <CheckCircle2 className="text-success" aria-hidden />
          <AlertTitle>The connection works</AlertTitle>
          <AlertDescription>
            {present.length > 0
              ? `All ${present.length} permissions are there.`
              : 'PRISM can read your costs.'}
          </AlertDescription>
        </Alert>
      ) : (
        <Alert variant="destructive">
          <XCircle aria-hidden />
          <AlertTitle>
            {missing.length > 0
              ? `${failedTitle}: ${missing.length} of ${result.checks.length} permissions are missing`
              : failedTitle}
          </AlertTitle>
          <AlertDescription>
            {missing.length > 0
              ? 'Add what is listed here in your provider, then test again. New permissions can take a few minutes to work.'
              : result.message}
          </AlertDescription>
        </Alert>
      )}
      {result.checks.length > 0 ? (
        <ul className="divide-y rounded-lg border">
          {[...missing, ...present].map((check) => (
            <li key={check.name} className="flex items-start gap-2.5 px-3 py-2">
              {check.ok ? (
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" aria-label="OK" />
              ) : (
                <XCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Missing" />
              )}
              <div className="min-w-0">
                <p className="font-mono text-xs break-all">{check.name}</p>
                <p className="mt-0.5 text-xs break-words text-muted-foreground">
                  {check.purpose}
                  {check.error ? `. ${check.error}` : ''}
                </p>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
