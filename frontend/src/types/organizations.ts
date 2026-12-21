export type OrgRole = "owner" | "admin" | "analyst" | "viewer";

export interface OrganizationOut {
  id: string;
  name: string;
  slug: string;
  created_at: string;
  my_role: OrgRole;
  member_count: number;
}

export interface MemberOut {
  user_id: string;
  email: string;
  full_name: string;
  role: OrgRole;
  is_active: boolean;
  joined_at: string;
}

export type InvitationStatus = "pending" | "accepted" | "revoked" | "expired";

export interface InvitationOut {
  id: string;
  email: string;
  role: OrgRole;
  status: InvitationStatus;
  expires_at: string;
  created_at: string;
}

export interface InvitationCreatedOut extends InvitationOut {
  token: string;
}

export interface InvitationPreviewOut {
  organization_name: string;
  email: string;
  role: OrgRole;
  status: InvitationStatus;
  expires_at: string;
}

export interface AuditLogOut {
  id: string;
  action: string;
  actor_user_id: string | null;
  actor_email: string | null;
  resource_type: string | null;
  resource_id: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface AuditLogPageOut {
  items: AuditLogOut[];
  total: number;
  limit: number;
  offset: number;
}
