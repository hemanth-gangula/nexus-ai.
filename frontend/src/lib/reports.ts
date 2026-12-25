import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { ReportOut } from "@/types/reports";

export const REPORT_FORMAT_LABEL: Record<ReportOut["format"], string> = {
  pdf: "PDF",
  excel: "Excel",
  csv: "CSV",
  json: "JSON",
};

/** Downloads through the API (it needs the auth header, so a plain link won't do). */
export async function downloadReport(report: ReportOut, organizationId: string | null) {
  try {
    const response = await apiClient.get(`/reports/${report.id}/download`, {
      params: { organization_id: organizationId },
      responseType: "blob",
    });
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = url;
    link.download = `nexus-report-${report.id}.${report.format === "excel" ? "xlsx" : report.format}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  } catch (error) {
    toast.error(extractErrorMessage(error));
  }
}
