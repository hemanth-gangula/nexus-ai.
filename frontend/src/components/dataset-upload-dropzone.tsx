"use client";

import { useCallback, useState } from "react";
import { FileSpreadsheet, UploadCloud } from "lucide-react";
import { useDropzone } from "react-dropzone";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { describeProblems } from "@/lib/import-problems";
import type { ExcelSheetOut, ImportResultOut } from "@/types/dataset";

// New (.xlsx) and old (.xls) Excel workbooks can both have several sheets to choose from.
const isExcel = (file: File) => /\.xlsx?$/i.test(file.name);

export function DatasetUploadDropzone({
  organizationId,
  onUploaded,
}: {
  organizationId: string;
  onUploaded: (result: ImportResultOut) => void;
}) {
  const [busy, setBusy] = useState<null | "reading" | "uploading">(null);
  // A workbook with several sheets waits here until the person picks one.
  const [choice, setChoice] = useState<{ file: File; sheets: ExcelSheetOut[]; selected: string } | null>(null);

  const upload = useCallback(
    async (file: File, sheet?: string, sheetCount = 1) => {
      setBusy("uploading");
      try {
        const formData = new FormData();
        formData.append("organization_id", organizationId);
        formData.append("file", file);
        if (sheet) {
          formData.append("sheet_name", sheet);
          // With several sheets, the name says which one this dataset is.
          if (sheetCount > 1) formData.append("dataset_name", `${file.name} – ${sheet}`);
        }
        const { data } = await apiClient.post<ImportResultOut>("/ingestion/upload", formData, {
          headers: { "Content-Type": "multipart/form-data" },
        });
        if (data.dataset) {
          const source = sheet && sheetCount > 1 ? `sheet ${sheet}` : file.name;
          const flagged = describeProblems(data.import_record);
          if (flagged) {
            // Flagged rows are kept in the data; the report lists them.
            toast.warning(`Imported ${data.dataset.row_count} rows from ${source}. Flagged: ${flagged}.`, {
              description: "Download the problems report under Recent imports.",
            });
          } else {
            toast.success(`Imported ${data.dataset.row_count} rows from ${source}`);
          }
        } else {
          toast.error(data.import_record.message || "Import failed");
        }
        setChoice(null);
        onUploaded(data);
      } catch (error) {
        toast.error(extractErrorMessage(error));
      } finally {
        setBusy(null);
      }
    },
    [organizationId, onUploaded]
  );

  const onDrop = useCallback(
    async (acceptedFiles: File[]) => {
      const file = acceptedFiles[0];
      if (!file) return;
      if (!isExcel(file)) return upload(file);

      setBusy("reading");
      let sheets: ExcelSheetOut[];
      try {
        const formData = new FormData();
        formData.append("organization_id", organizationId);
        formData.append("file", file);
        sheets = (
          await apiClient.post<ExcelSheetOut[]>("/ingestion/sheets", formData, {
            headers: { "Content-Type": "multipart/form-data" },
          })
        ).data;
      } catch (error) {
        toast.error(extractErrorMessage(error));
        setBusy(null);
        return;
      }
      setBusy(null);
      const withData = sheets.filter((s) => s.rows > 0);
      if (sheets.length <= 1 || withData.length === 0) return upload(file, sheets[0]?.name, sheets.length);
      setChoice({ file, sheets, selected: withData[0].name });
    },
    [organizationId, upload]
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    multiple: false,
    disabled: !!busy || !!choice,
    accept: {
      "text/csv": [".csv"],
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
      "application/vnd.ms-excel": [".xls"],
    },
  });

  if (choice) {
    return (
      <div className="rounded-xl border border-border bg-card p-5" data-testid="sheet-picker">
        <div className="mb-1 flex items-center gap-2 text-sm font-medium">
          <FileSpreadsheet className="h-4 w-4 text-primary" />
          {choice.file.name} has {choice.sheets.length} sheets
        </div>
        <p className="mb-4 text-xs text-muted-foreground">Choose the sheet to import. You can upload the file again for another sheet.</p>
        <fieldset className="flex flex-col gap-2" disabled={busy === "uploading"}>
          <legend className="sr-only">Sheet</legend>
          {choice.sheets.map((s) => {
            const empty = s.rows === 0;
            const selected = choice.selected === s.name;
            return (
              <label
                key={s.name}
                data-testid="sheet-option"
                className={`flex cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 text-sm transition-colors ${
                  selected ? "border-primary/50 bg-primary/10" : "border-border hover:bg-muted/50"
                } ${empty ? "cursor-not-allowed opacity-50" : ""}`}
              >
                <input
                  type="radio"
                  name="sheet"
                  className="mt-1"
                  value={s.name}
                  checked={selected}
                  disabled={empty}
                  onChange={() => setChoice({ ...choice, selected: s.name })}
                />
                <span className="min-w-0">
                  <span className="block font-medium">{s.name}</span>
                  <span className="block text-xs text-muted-foreground">
                    {empty
                      ? "Empty"
                      : `${s.rows.toLocaleString()} rows · ${s.columns} columns${
                          s.column_names.length ? ` · ${s.column_names.join(", ")}${s.columns > s.column_names.length ? ", …" : ""}` : ""
                        }`}
                  </span>
                </span>
              </label>
            );
          })}
        </fieldset>
        <div className="mt-4 flex gap-2">
          <button
            type="button"
            className="btn-primary"
            data-testid="sheet-import"
            disabled={busy === "uploading"}
            onClick={() => upload(choice.file, choice.selected, choice.sheets.length)}
          >
            {busy === "uploading" ? "Importing…" : `Import ${choice.selected}`}
          </button>
          <button type="button" className="btn-secondary" disabled={busy === "uploading"} onClick={() => setChoice(null)}>
            Cancel
          </button>
        </div>
      </div>
    );
  }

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
        {busy ? (
          <span className="h-5 w-5 animate-spin rounded-full border-2 border-primary/30 border-t-primary" />
        ) : (
          <UploadCloud className="h-5 w-5" />
        )}
      </span>
      {busy === "reading" ? (
        <span className="text-sm font-medium">Reading the workbook…</span>
      ) : busy ? (
        <span className="text-sm font-medium">Uploading and profiling…</span>
      ) : isDragActive ? (
        <span className="text-sm font-medium">Drop the file to upload</span>
      ) : (
        <>
          <span className="text-sm">
            <span className="font-medium text-primary">Click to upload</span> or drag and drop
          </span>
          <span className="mt-1 text-xs text-muted-foreground">CSV, XLSX or XLS · for a workbook with several sheets you choose one</span>
        </>
      )}
    </div>
  );
}
