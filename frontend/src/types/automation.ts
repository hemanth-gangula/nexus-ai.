export interface WorkflowExecutionOut {
  id: string;
  workflow_name: string;
  direction: "outbound" | "inbound";
  status: "pending_approval" | "success" | "failed" | "dismissed";
  payload: Record<string, unknown>;
  response: Record<string, unknown> | null;
  error_message: string;
  created_at: string;
  triggered_by_user_id: string | null;
  // Who approved or dismissed a pending request, and when.
  decided_by_user_id: string | null;
  decided_at: string | null;
  dismiss_reason: string | null;
}

export interface WorkflowDefinition {
  name: string;
  title: string;
  description: string;
  path: string;
  template: string;
}

export interface N8nStatus {
  configured: boolean;
  reachable: boolean;
  detail: string;
}
