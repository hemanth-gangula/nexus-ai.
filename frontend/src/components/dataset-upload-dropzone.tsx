"use client";

import { useCallback, useState } from "react";
import { UploadCloud } from "lucide-react";
import { useDropzone } from "react-dropzone";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { ImportResultOut } from "@/types/dataset";

export function DatasetUploadDropzone({
  organizationId,
  onUploaded,
}: {
  organizationId: string;
  onUploaded: (result: ImportResultOut) => void;
}) {
  const [isUploading, setIsUploading] = useState(false);

  const onDrop = useCallback(
    async (acceptedFiles: File[]) => {
      const file = acceptedFiles[0];
      if (!file) return;

      setIsUploading(true);
      try {
        const formData = new FormData();
        formData.append("organization_id", organizationId);
        formData.append("file", file);

        const { data } = await apiClient.post<ImportResultOut>("/ingestion/upload", formData, {
          headers: { "Content-Type": "multipart/form-data" },
        });

        if (data.dataset) {
          toast.success(`Imported ${data.dataset.row_count} rows from ${file.name}`);
        } else {
          toast.error(data.import_record.message || "Import failed");
        }
        onUploaded(data);
      } catch (error) {
        toast.error(extractErrorMessage(error));
      } finally {
        setIsUploading(false);
      }
    },
    [organizationId, onUploaded]
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    multiple: false,
    accept: {
      "text/csv": [".csv"],
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
      "application/vnd.ms-excel": [".xls"],
    },
  });

  return (
    <div
      {...getRootProps()}
      data-testid="dataset-dropzone"
      className={`group flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
        isDragActive ? "border-primary/60 bg-primary/5" : "border-border bg-card hover:border-primary/40 hover:bg-primary/[0.03]"
      }`}
    >
      <input {...getInputProps()} data-testid="dataset-file-input" />
      <span className="mb-3 inline-flex h-11 w-11 items-center justify-center rounded-full bg-primary/10 text-primary">
        {isUploading ? (
          <span className="h-5 w-5 animate-spin rounded-full border-2 border-primary/30 border-t-primary" />
        ) : (
          <UploadCloud className="h-5 w-5" />
        )}
      </span>
      {isUploading ? (
        <span className="text-sm font-medium">Uploading and profiling…</span>
      ) : isDragActive ? (
        <span className="text-sm font-medium">Drop the file to upload</span>
      ) : (
        <>
          <span className="text-sm">
            <span className="font-medium text-primary">Click to upload</span> or drag and drop
          </span>
          <span className="mt-1 text-xs text-muted-foreground">CSV, XLSX or XLS</span>
        </>
      )}
    </div>
  );
}
