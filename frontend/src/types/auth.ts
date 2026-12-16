export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface Membership {
  organization_id: string;
  organization_name: string;
  role: "owner" | "admin" | "analyst" | "viewer";
}

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  memberships: Membership[];
}
