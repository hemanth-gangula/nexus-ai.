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
