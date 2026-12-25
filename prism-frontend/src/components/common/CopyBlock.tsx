/** PRISM FinOps — read-only code with a copy button. */

'use client';

import { Check, Copy } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

interface CopyBlockProps {
  value: string;
  label: string;
  help?: string;
  disabled?: boolean;
  className?: string;
}

export function CopyBlock({ value, label, help, disabled, className }: CopyBlockProps) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error('Your browser blocked copying. Select the text and copy it yourself.');
    }
  }

  return (
    <div className={cn('overflow-hidden rounded-lg border', className)}>
      <div className="flex items-start justify-between gap-3 bg-muted px-3 py-2">
        <div className="min-w-0">
          <p className="text-sm font-medium">{label}</p>
          {help ? <p className="mt-0.5 text-xs text-muted-foreground">{help}</p> : null}
        </div>
        <Button
          size="sm"
          variant="outline"
          onClick={copy}
          disabled={disabled}
          aria-label={`Copy ${label}`}
        >
          {copied ? <Check /> : <Copy />}
          <span aria-live="polite">{copied ? 'Copied' : 'Copy'}</span>
        </Button>
      </div>
      <pre
        tabIndex={0}
        aria-label={label}
        className="max-h-56 overflow-auto p-3 font-mono text-xs leading-relaxed wrap-anywhere whitespace-pre-wrap"
      >
        {value}
      </pre>
    </div>
  );
}
