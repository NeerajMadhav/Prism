/** PRISM FinOps — team and invite types. */

import type { Role } from '@/types/api';

export interface TeamMember {
  id: string;
  user_id: string;
  name: string;
  email: string;
  avatar_url?: string;
  role: Role;
  joined_at: string;
}

export interface Invite {
  id: string;
  email: string;
  role: Role;
  created_at: string;
  expires_at: string;
  expired: boolean;
}

export interface InviteMemberRequest {
  email: string;
  role: Role;
}

/** `invite_url` is only present when the email could not be sent. */
export interface InviteCreated {
  message: string;
  invite_id: string;
  email_sent: boolean;
  invite_url: string | null;
}

export interface InviteDetails {
  email: string;
  org_name: string;
  role: Role;
  has_account: boolean;
}

export interface AcceptInviteRequest {
  token: string;
  org_id: string;
  name?: string;
  password?: string;
}
