/** PRISM FinOps — main navigation, shared by the sidebar, page tabs, mobile menu and search.
 *
 * Related pages share one menu entry and show as tabs. Every tab keeps its own address, so links in
 * emails and bookmarks stay valid. To add a page, add a tab here first; a new menu entry is only for
 * something that fits nowhere else.
 */

import {
  AlertTriangle,
  Cloud,
  FileText,
  LayoutDashboard,
  PiggyBank,
  Receipt,
  Settings,
  type LucideIcon,
} from 'lucide-react';

import { ROUTES } from '@/lib/constants/routes';

export interface NavTab {
  href: string;
  label: string;
  adminOnly?: boolean;
  /** Other words people search for. */
  keywords?: string[];
}

/** Its address is that of the first tab, when it has tabs. */
export interface NavItem extends NavTab {
  icon: LucideIcon;
  tabs?: NavTab[];
}

export const NAV_ITEMS: NavItem[] = [
  { href: ROUTES.dashboard, label: 'Dashboard', icon: LayoutDashboard },
  {
    href: ROUTES.costs,
    label: 'Costs',
    icon: Receipt,
    tabs: [
      { href: ROUTES.costs, label: 'Overview' },
      { href: ROUTES.allocation, label: 'Allocation', keywords: ['tags', 'teams', 'rules'] },
      { href: ROUTES.metrics, label: 'Unit costs', keywords: ['metrics'] },
      { href: ROUTES.forecasts, label: 'Forecast' },
    ],
  },
  {
    href: ROUTES.recommendations,
    label: 'Savings',
    icon: PiggyBank,
    tabs: [
      { href: ROUTES.recommendations, label: 'Recommendations' },
      { href: ROUTES.commitments, label: 'Commitments', keywords: ['reservations'] },
      { href: ROUTES.resources, label: 'Resources', keywords: ['unused'] },
      { href: ROUTES.scorecard, label: 'Scorecard' },
    ],
  },
  {
    href: ROUTES.alerts,
    label: 'Alerts & budgets',
    icon: AlertTriangle,
    tabs: [
      { href: ROUTES.alerts, label: 'Alerts' },
      { href: ROUTES.caps, label: 'Budgets', keywords: ['limits'] },
    ],
  },
  { href: ROUTES.reports, label: 'Reports', icon: FileText },
  { href: ROUTES.accounts, label: 'Connections', icon: Cloud },
  {
    href: ROUTES.settingsOrg,
    label: 'Settings',
    icon: Settings,
    tabs: [
      { href: ROUTES.settingsOrg, label: 'Organization' },
      { href: ROUTES.settingsTeam, label: 'Team', keywords: ['people', 'invite'] },
      { href: ROUTES.settingsNotifications, label: 'Notifications', keywords: ['email', 'slack'] },
      { href: ROUTES.settingsSecurity, label: 'Sign-in', adminOnly: true, keywords: ['sso'] },
      {
        href: ROUTES.settingsIntegrations,
        label: 'Integrations',
        adminOnly: true,
        keywords: ['api keys', 'webhooks'],
      },
      { href: ROUTES.settingsActivity, label: 'Activity', adminOnly: true, keywords: ['audit'] },
      { href: ROUTES.settingsProfile, label: 'Profile', keywords: ['password'] },
    ],
  },
];

function covers(href: string, pathname: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** The menu entry a path belongs to, whether it is a page of its own, a tab or a detail page. */
export function activeNavItem(pathname: string): NavItem | undefined {
  return NAV_ITEMS.find((item) =>
    [item.href, ...(item.tabs ?? []).map((tab) => tab.href)].some((href) => covers(href, pathname)),
  );
}

/** The open tab within its menu entry. */
export function activeNavTab(pathname: string): NavTab | undefined {
  return activeNavItem(pathname)?.tabs?.find((tab) => covers(tab.href, pathname));
}
