import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { ImportRecordOut } from "@/types/dataset";

/** "1 duplicate row, 1 empty row" - what the upload flagged, in words. */
export function describeProblems(record: ImportRecordOut): string {
  const { duplicate, empty, other } = record.problem_counts;
  const parts = [
    duplicate && `${duplicate} duplicate ${duplicate === 1 ? "row" : "rows"}`,
    empty && `${empty} empty ${empty === 1 ? "row" : "rows"}`,
    other && `${other} other ${other === 1 ? "problem" : "problems"}`,
  ].filter(Boolean);
  return parts.join(", ");
}

/** Downloads through the API (it needs the auth header, so a plain link won't do). */
export async function downloadImportProblems(record: ImportRecordOut, organizationId: string | null) {
  try {
    const response = await apiClient.get(`/ingestion/history/${record.id}/problems`, {
      params: { organization_id: organizationId },
      responseType: "blob",
    });
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${record.filename.replace(/\.[^.]+$/, "")}-problems.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  } catch (error) {
    toast.error(extractErrorMessage(error));
  }
}
