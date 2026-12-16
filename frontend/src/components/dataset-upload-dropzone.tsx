"use client";

import { useCallback, useState } from "react";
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
      className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-10 text-center text-sm transition-colors ${
        isDragActive ? "border-white/60 bg-white/5" : "border-white/20"
      }`}
    >
      <input {...getInputProps()} data-testid="dataset-file-input" />
      {isUploading ? (
        <span>Uploading…</span>
      ) : isDragActive ? (
        <span>Drop the file to upload</span>
      ) : (
        <span>Drag and drop a CSV or Excel file here, or click to browse</span>
      )}
    </div>
  );
}
