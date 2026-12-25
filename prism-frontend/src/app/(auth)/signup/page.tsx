import type { Metadata } from 'next';

import { AuthSplitLayout } from '@/components/auth/AuthSplitLayout';
import { SignupForm } from '@/components/auth/SignupForm';

export const metadata: Metadata = {
  title: 'Sign up',
};

export default function SignupPage() {
  return (
    <AuthSplitLayout title="Create a workspace" subtitle="You become its admin and can invite others to view.">
      <SignupForm />
    </AuthSplitLayout>
  );
}
