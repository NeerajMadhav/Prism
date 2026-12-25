/** PRISM FinOps — list of email addresses with add and remove. */

'use client';

import { X } from 'lucide-react';
import { useState } from 'react';
import { z } from 'zod';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

interface EmailListInputProps {
  id: string;
  label: string;
  value: string[];
  onChange: (emails: string[]) => void;
  disabled?: boolean;
}

/** Splits pasted text on commas, semicolons and spaces, and separates out invalid parts. */
export function parseEmails(text: string): { valid: string[]; invalid: string[] } {
  const parts = text.split(/[\s,;]+/).filter(Boolean);
  const isEmail = (part: string) => z.email().safeParse(part).success;
  return {
    valid: parts.filter(isEmail).map((part) => part.toLowerCase()),
    invalid: parts.filter((part) => !isEmail(part)),
  };
}

export function EmailListInput({ id, label, value, onChange, disabled }: EmailListInputProps) {
  const [draft, setDraft] = useState('');
  const [error, setError] = useState<string | null>(null);

  function add() {
    const { valid, invalid } = parseEmails(draft);
    if (valid.length > 0) onChange([...new Set([...value, ...valid])]);
    // What could not be used stays in the box so it can be corrected.
    setDraft(invalid.join(', '));
    setError(invalid.length > 0 ? `Not a valid email: ${invalid.join(', ')}` : null);
  }

  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {value.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5">
          {value.map((email) => (
            <li
              key={email}
              className="inline-flex max-w-full items-center gap-1 rounded-md bg-muted py-0.5 pr-0.5 pl-2 text-sm"
            >
              <span className="truncate">{email}</span>
              {disabled ? null : (
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label={`Remove ${email}`}
                  onClick={() => onChange(value.filter((item) => item !== email))}
                >
                  <X />
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {disabled ? null : (
        <div className="flex gap-2">
          <Input
            id={id}
            inputMode="email"
            placeholder="name@company.com"
            value={draft}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? `${id}-error` : undefined}
            onChange={(e) => {
              setDraft(e.target.value);
              setError(null);
            }}
            onBlur={() => (draft.trim() ? add() : undefined)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ',') {
                e.preventDefault();
                add();
              }
            }}
          />
          <Button variant="outline" onClick={add} disabled={!draft.trim()}>
            Add
          </Button>
        </div>
      )}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
