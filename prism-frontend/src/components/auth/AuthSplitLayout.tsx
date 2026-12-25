/** PRISM FinOps — centered card for every signed-out page. */

import type { ReactNode } from 'react';

import { BrandMark } from '@/components/layout/BrandMark';

interface AuthSplitLayoutProps {
  title: string;
  subtitle?: string;
  children: ReactNode;
}

export function AuthSplitLayout({ title, subtitle, children }: AuthSplitLayoutProps) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center px-4 py-10">
      <BrandMark className="mb-6 text-lg" />
      <div className="w-full max-w-md rounded-xl border bg-card p-6 sm:p-8">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle ? <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p> : null}
        <div className="mt-6">{children}</div>
      </div>
    </main>
  );
}
