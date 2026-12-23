export interface WorkflowExecutionOut {
  id: string;
  workflow_name: string;
  direction: "outbound" | "inbound";
  status: "pending_approval" | "success" | "failed";
  payload: Record<string, unknown>;
  response: Record<string, unknown> | null;
  error_message: string;
  created_at: string;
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
