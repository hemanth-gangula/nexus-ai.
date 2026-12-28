"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { Copy, FileSpreadsheet, UploadCloud } from "lucide-react";
import { useDropzone } from "react-dropzone";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { sha256Hex } from "@/lib/file-hash";
import { describeProblems } from "@/lib/import-problems";
import { timeAgo } from "@/lib/overview";
import type { DuplicateDatasetOut, ExcelSheetOut, ImportResultOut } from "@/types/dataset";

// New (.xlsx) and old (.xls) Excel workbooks can both have several sheets to choose from.
const isExcel = (file: File) => /\.xlsx?$/i.test(file.name);

export function DatasetUploadDropzone({
  organizationId,
  onUploaded,
}: {
  organizationId: string;
  onUploaded: (result: ImportResultOut) => void;
}) {
  const [busy, setBusy] = useState<null | "reading" | "checking" | "uploading">(null);
  // A workbook with several sheets waits here until the person picks one.
  const [choice, setChoice] = useState<{ file: File; sheets: ExcelSheetOut[]; selected: string } | null>(null);
  // The same file (and sheet) was uploaded before: wait for the person to choose.
  const [duplicate, setDuplicate] = useState<{
    file: File;
    sheet?: string;
    sheetCount: number;
    matches: DuplicateDatasetOut[];
  } | null>(null);

  const upload = useCallback(
    async (file: File, sheet?: string, sheetCount = 1, knownDuplicate = false) => {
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
          // The check before uploading couldn't run (no Web Crypto): say it afterwards.
          if (data.duplicates?.length && !knownDuplicate) {
            toast.info(`This file was already uploaded as ${data.duplicates[0].name}`);
          }
        } else {
          toast.error(data.import_record.message || "Import failed");
        }
        setChoice(null);
        setDuplicate(null);
        onUploaded(data);
      } catch (error) {
        toast.error(extractErrorMessage(error));
      } finally {
        setBusy(null);
      }
    },
    [organizationId, onUploaded]
  );

  // Fingerprint the file here and ask whether it was uploaded before; a check
  // that fails never stops the upload.
  const checkThenUpload = useCallback(
    async (file: File, sheet?: string, sheetCount = 1) => {
      setBusy("checking");
      let matches: DuplicateDatasetOut[] = [];
      try {
        const sha256 = await sha256Hex(file);
        if (sha256) {
          matches = (
            await apiClient.post<DuplicateDatasetOut[]>("/ingestion/duplicates", {
              organization_id: organizationId,
              sha256,
              size: file.size,
              sheet_name: sheet ?? null,
            })
          ).data;
        }
      } catch {
        matches = [];
      }
      if (matches.length > 0) {
        setBusy(null);
        setChoice(null);
        setDuplicate({ file, sheet, sheetCount, matches });
        return;
      }
      await upload(file, sheet, sheetCount);
    },
    [organizationId, upload]
  );

  const onDrop = useCallback(
    async (acceptedFiles: File[], _rejected: unknown, event: unknown) => {
      // Clear the file input, or choosing the same file again fires no change and nothing happens.
      const target = (event as Event | undefined)?.target;
      if (target instanceof HTMLInputElement) target.value = "";
      const file = acceptedFiles[0];
      if (!file) return;
      if (!isExcel(file)) return checkThenUpload(file);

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
      if (sheets.length <= 1 || withData.length === 0) return checkThenUpload(file, sheets[0]?.name, sheets.length);
      setChoice({ file, sheets, selected: withData[0].name });
    },
    [organizationId, checkThenUpload]
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    multiple: false,
    disabled: !!busy || !!choice || !!duplicate,
    accept: {
      "text/csv": [".csv"],
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
      "application/vnd.ms-excel": [".xls"],
    },
  });

  if (duplicate) {
    const { file, sheet, sheetCount, matches } = duplicate;
    const what = sheet && sheetCount > 1 ? `Sheet ${sheet} of ${file.name}` : file.name;
    return (
      <div className="rounded-xl border border-warning/40 bg-card p-5" data-testid="duplicate-warning">
        <div className="mb-1 flex items-center gap-2 text-sm font-medium">
          <Copy className="h-4 w-4 text-warning" />
          <span data-testid="duplicate-title">{what} was already uploaded</span>
        </div>
        <p className="mb-3 text-xs text-muted-foreground">
          It has exactly the same content as {matches.length === 1 ? "this dataset" : "these datasets"}. Uploading it
          again makes another dataset with the same data.
        </p>
        <ul className="mb-4 flex flex-col gap-2">
          {matches.map((m) => (
            <li
              key={m.id}
              data-testid="duplicate-match"
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-sm"
            >
              <span className="min-w-0">
                <span className="font-medium">{m.name}</span>
                <span className="text-xs text-muted-foreground">
                  {" "}
                  · {m.row_count.toLocaleString()} rows · uploaded {timeAgo(m.created_at)}
                  {m.uploaded_by ? ` by ${m.uploaded_by}` : ""}
                </span>
              </span>
              <Link
                href={`/dashboard/datasets/${m.id}/profile`}
                className="text-xs text-primary hover:underline"
                data-testid="duplicate-open"
              >
                Open
              </Link>
            </li>
          ))}
        </ul>
        <div className="flex gap-2">
          <button
            type="button"
            className="btn-secondary"
            data-testid="duplicate-upload-anyway"
            disabled={busy === "uploading"}
            onClick={() => upload(file, sheet, sheetCount, true)}
          >
            {busy === "uploading" ? "Uploading…" : "Upload anyway"}
          </button>
          <button
            type="button"
            className="btn-ghost"
            data-testid="duplicate-cancel"
            disabled={busy === "uploading"}
            onClick={() => setDuplicate(null)}
          >
            Cancel
          </button>
        </div>
      </div>
    );
  }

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
            disabled={busy !== null}
            onClick={() => checkThenUpload(choice.file, choice.selected, choice.sheets.length)}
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
      ) : busy === "checking" ? (
        <span className="text-sm font-medium">Checking for an earlier upload…</span>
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
