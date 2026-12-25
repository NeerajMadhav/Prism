/** PRISM FinOps — company name and logo on every report: page, PDF and email. */

'use client';

import { ImageUp } from 'lucide-react';
import { useRef, useState } from 'react';

import { Field } from '@/components/common/Field';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { useUpdateBranding } from '@/lib/hooks/useReports';
import { LOGO_TYPES, logoProblem, readDataUrl } from '@/lib/utils/image';
import type { ReportBranding } from '@/types/reports';

interface BrandingDialogProps {
  orgId: string;
  branding: ReportBranding;
  onClose: () => void;
}

export function BrandingDialog({ orgId, branding, onClose }: BrandingDialogProps) {
  const update = useUpdateBranding(orgId);
  const picker = useRef<HTMLInputElement>(null);
  const [name, setName] = useState(branding.company_name);
  const [logo, setLogo] = useState(branding.logo);
  const [error, setError] = useState<string>();

  async function pick(file: File | undefined) {
    if (!file) return;
    const problem = logoProblem(file);
    setError(problem ?? undefined);
    if (problem) return;
    try {
      setLogo(await readDataUrl(file));
    } catch {
      setError('The file could not be read. Try another one.');
    }
  }

  function save() {
    update.mutate(
      {
        company_name: name.trim(),
        // Sent only when it changed; null removes it.
        ...(logo === branding.logo ? {} : { logo: logo?.split(',')[1] ?? null }),
      },
      { onSuccess: onClose },
    );
  }

  return (
    <Dialog open onOpenChange={(open) => (open ? undefined : onClose())}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Report branding</DialogTitle>
          <DialogDescription>
            Shown at the top of every report: on this page, in the PDF and in the email.
          </DialogDescription>
        </DialogHeader>
        <Field id="brand-name" label="Company name">
          <Input
            id="brand-name"
            value={name}
            maxLength={120}
            onChange={(event) => setName(event.target.value)}
          />
        </Field>
        <Field
          id="brand-logo"
          label="Logo"
          help="PNG or JPEG, up to 500 KB. A wide logo with a transparent or white background looks best."
          error={error}
        >
          <div className="flex flex-wrap items-center gap-3">
            {logo ? (
              // Reports are white, so the logo is previewed on white in dark mode too.
              <span className="rounded-lg border bg-white p-2">
                {/* eslint-disable-next-line @next/next/no-img-element -- a data URL has nothing to optimize */}
                <img src={logo} alt="Current logo" className="h-12 max-w-44 object-contain" />
              </span>
            ) : null}
            <Button id="brand-logo" variant="outline" onClick={() => picker.current?.click()}>
              <ImageUp aria-hidden />
              {logo ? 'Replace' : 'Upload logo'}
            </Button>
            {logo ? (
              <Button variant="ghost" onClick={() => setLogo(null)}>
                Remove
              </Button>
            ) : null}
            <input
              ref={picker}
              type="file"
              aria-label="Logo file"
              accept={LOGO_TYPES.join(',')}
              className="hidden"
              onChange={(event) => {
                void pick(event.target.files?.[0]);
                // Lets the same file be picked again after removing it.
                event.target.value = '';
              }}
            />
          </div>
        </Field>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!name.trim() || update.isPending} onClick={save}>
            {update.isPending ? 'Saving…' : 'Save'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
