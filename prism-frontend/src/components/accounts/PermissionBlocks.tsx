/** PRISM FinOps — read-only permissions to copy into the customer's own cloud. */

'use client';

import { AlertTriangle, CheckCircle2, ExternalLink, KeyRound } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import { CopyBlock } from '@/components/common/CopyBlock';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { canGenerateKeyPair, generateKeyPair, type KeyPair } from '@/lib/utils/keyPair';
import type { ConnectionSetup } from '@/types/accounts';

interface PermissionBlocksProps {
  setup: ConnectionSetup;
  keyPair: KeyPair | null;
  onKeyPair: (pair: KeyPair) => void;
}

export function PermissionBlocks({ setup, keyPair, onKeyPair }: PermissionBlocksProps) {
  const [generating, setGenerating] = useState(false);
  const needsKeyPair = setup.blocks.some((block) => block.code?.includes('{public_key'));
  const canGenerate = canGenerateKeyPair();

  async function generate() {
    setGenerating(true);
    try {
      onKeyPair(await generateKeyPair());
    } catch {
      toast.error('Your browser could not create a key pair. Create one yourself with OpenSSL.');
    } finally {
      setGenerating(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {setup.links.map((link) => (
          <Button
            key={link.url}
            size="sm"
            variant="outline"
            nativeButton={false}
            render={<a href={link.url} target="_blank" rel="noreferrer" />}
          >
            {link.label}
            <ExternalLink aria-label="(opens in a new tab)" />
          </Button>
        ))}
      </div>
      {setup.warning ? (
        <Alert>
          <AlertTriangle className="text-warning" aria-hidden />
          <AlertTitle>Before you continue</AlertTitle>
          <AlertDescription className="wrap-anywhere">{setup.warning}</AlertDescription>
        </Alert>
      ) : null}
      {needsKeyPair ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-4">
          <div className="min-w-0 flex-1 basis-64">
            <p className="flex items-center gap-1.5 text-sm font-medium">
              {keyPair ? (
                <CheckCircle2 className="size-4 text-success" aria-hidden />
              ) : (
                <KeyRound className="size-4" aria-hidden />
              )}
              {keyPair ? 'Key pair ready' : 'Create a key pair first'}
            </p>
            <p className="mt-0.5 text-sm text-muted-foreground">
              {keyPair
                ? 'The public key is in the script. The private key is in the form below.'
                : canGenerate
                  ? 'It is made in your browser. The script needs its public half.'
                  : 'This page is not on HTTPS, so your browser cannot make one. Create it with OpenSSL, put the public key in the script and paste the private key below.'}
            </p>
          </div>
          {canGenerate && !keyPair ? (
            <Button onClick={generate} disabled={generating}>
              {generating ? 'Generating…' : 'Generate key pair'}
            </Button>
          ) : null}
        </div>
      ) : null}
      {setup.blocks.map((block) =>
        block.code === null ? (
          <div key={block.title} className="rounded-lg border px-4 py-3">
            <p className="text-sm font-medium">{block.title}</p>
            <p className="mt-1 text-sm text-muted-foreground">{block.help}</p>
          </div>
        ) : (
          <CopyBlock
            key={block.title}
            label={block.title}
            help={block.help}
            value={
              keyPair
                ? block.code
                    .replace('{public_key_pem}', keyPair.publicKeyPem)
                    .replace('{public_key}', keyPair.publicKey)
                : block.code
            }
            // Copied without its key, the script would create a user nobody can sign in as.
            disabled={needsKeyPair && canGenerate && !keyPair}
          />
        ),
      )}
    </div>
  );
}
