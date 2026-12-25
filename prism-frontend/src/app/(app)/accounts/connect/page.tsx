/** PRISM FinOps — old address of the connect form, kept for bookmarks. */

import { redirect } from 'next/navigation';

import { ROUTES } from '@/lib/constants/routes';

export default function ConnectAccountPage() {
  redirect(ROUTES.accountsConnect);
}
