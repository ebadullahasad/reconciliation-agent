"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useBatchStatus } from "@/hooks/useBatchStatus";
import { describeError, requestUploadUrls } from "@/lib/api";
import { ALLOWED_EXTENSIONS, MAX_FILES_PER_BATCH, checkFile, contentTypeFor } from "@/lib/files";
import { uploadToS3 } from "@/lib/s3";
import type { BatchFileStatus, Category } from "@/lib/types";
import { type SideState, sideStateFrom } from "./sideState";

type Phase = "idle" | "sending" | "tracking";

interface Props {
  category: Category;
  title: string;
  hint: string;
  onStateChange: (category: Category, state: SideState) => void;
}

export function UploadCard({ category, title, hint, onStateChange }: Props) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [phase, setPhase] = useState<Phase>("idle");
  const [batchId, setBatchId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  // Files that S3 refused in this browser, with the reason.
  const [storageErrors, setStorageErrors] = useState<Record<string, string>>({});
  const { status, error: pollError } = useBatchStatus(batchId);

  const allStorageFailed =
    phase === "tracking" && files.length > 0 && files.every((f) => storageErrors[f.name]);
  const sideState = sideStateFrom(phase, status, allStorageFailed);

  useEffect(() => {
    onStateChange(category, sideState);
  }, [category, sideState, onStateChange]);

  const problems = new Map(
    files.map((f) => [f.name, checkFile(f, category)] as const).filter(([, p]) => p !== null),
  );

  function addFiles(picked: FileList | null) {
    if (!picked?.length) return;
    setFormError(null);
    setFiles((current) => {
      const byName = new Map(current.map((f) => [f.name, f]));
      for (const f of Array.from(picked)) byName.set(f.name, f); // same name replaces
      return Array.from(byName.values());
    });
    if (inputRef.current) inputRef.current.value = "";
  }

  function removeFile(name: string) {
    setFiles((current) => current.filter((f) => f.name !== name));
    setFormError(null);
  }

  function reset() {
    setFiles([]);
    setPhase("idle");
    setBatchId(null);
    setFormError(null);
    setStorageErrors({});
  }

  async function onUpload() {
    if (files.length === 0 || problems.size > 0) return;
    if (files.length > MAX_FILES_PER_BATCH) {
      setFormError(`Remove some files. Up to ${MAX_FILES_PER_BATCH} go in one upload.`);
      return;
    }

    setPhase("sending");
    setFormError(null);
    try {
      // 1. One signed upload slip per file from the backend.
      const batch = await requestUploadUrls({
        category,
        files: files.map((f) => ({ filename: f.name, content_type: contentTypeFor(f.name) })),
      });
      setBatchId(batch.batch_id); // polling starts now
      setPhase("tracking");

      // 2. Every file goes straight to S3, in parallel.
      const byName = new Map(files.map((f) => [f.name, f]));
      const results = await Promise.allSettled(
        batch.files.map((target) => uploadToS3(target, byName.get(target.filename)!)),
      );
      const failed: Record<string, string> = {};
      results.forEach((result, i) => {
        if (result.status === "rejected") failed[batch.files[i].filename] = describeError(result.reason);
      });
      setStorageErrors(failed);
    } catch (e) {
      setFormError(describeError(e));
      setPhase("idle");
    }
  }

  const rows: Row[] =
    phase === "tracking"
      ? (status?.files ?? files.map((f) => pendingRow(f.name))).map((file) => {
          // S3 refused it: the server keeps saying "uploading" until the slip expires.
          const storageError = storageErrors[file.filename];
          const failedHere = storageError && file.status === "uploading";
          return {
            name: file.filename,
            size: files.find((f) => f.name === file.filename)?.size,
            state: failedHere ? "failed" : file.status,
            note: failedHere
              ? storageError
              : file.status === "done" && file.rows_inserted !== null
                ? `${file.rows_inserted} ${file.rows_inserted === 1 ? "row" : "rows"} added`
                : file.message,
          };
        })
      : files.map((f) => ({ name: f.name, size: f.size, state: "selected", note: problems.get(f.name) ?? null }));

  const accept = ALLOWED_EXTENSIONS[category].join(",");
  const editable = phase === "idle";

  return (
    <section
      aria-labelledby={`${inputId}-title`}
      className="flex flex-col rounded-2xl border border-rule bg-surface p-6 shadow-[0_1px_0_var(--color-rule),0_12px_32px_-18px_rgb(19_35_63/0.25)] md:p-7"
    >
      <div className="flex items-baseline justify-between gap-4">
        <h2 id={`${inputId}-title`} className="font-display text-xl font-bold tracking-tight">
          {title}
        </h2>
        <SideTag state={sideState} />
      </div>
      <p className="mt-1 text-sm text-muted">{hint}</p>

      {editable && (
        <label
          htmlFor={inputId}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            addFiles(e.dataTransfer.files);
          }}
          className={`ledger-lines mt-5 flex min-h-36 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ledger ${
            dragging ? "border-ledger bg-ledger-soft" : "border-rule hover:border-muted/60"
          }`}
        >
          <UploadGlyph />
          <span className="mt-3 text-sm font-medium">
            Drop files here or <span className="text-ledger underline underline-offset-4">choose files</span>
          </span>
          <input
            ref={inputRef}
            id={inputId}
            type="file"
            multiple
            accept={accept}
            onChange={(e) => addFiles(e.target.files)}
            className="sr-only"
          />
        </label>
      )}

      {rows.length > 0 && (
        <ul className="mt-5 divide-y divide-rule/70 border-y border-rule/70">
          {rows.map((row) => (
            <FileRow key={row.name} row={row} onRemove={editable ? () => removeFile(row.name) : undefined} />
          ))}
        </ul>
      )}

      <div aria-live="polite" className="empty:hidden mt-4 space-y-1 text-sm">
        {formError && <p className="text-alert">{formError}</p>}
        {status?.message && (
          <p className={status.status === "failed" ? "text-alert" : status.status === "action_required" ? "text-amber" : "text-muted"}>
            {status.message}
          </p>
        )}
        {pollError && <p className="text-alert">Progress can&apos;t be checked right now: {pollError}</p>}
      </div>

      <div className="mt-auto flex items-center justify-end gap-3 pt-6">
        {phase === "tracking" ? (
          <button onClick={reset} className={secondaryButton}>
            Upload more files
          </button>
        ) : (
          <>
            {files.length > 0 && editable && (
              <button onClick={() => setFiles([])} className={secondaryButton}>
                Clear
              </button>
            )}
            <button
              onClick={onUpload}
              disabled={!editable || files.length === 0 || problems.size > 0}
              className={primaryButton}
            >
              {phase === "sending"
                ? "Uploading…"
                : files.length > 0
                  ? `Upload ${files.length} ${files.length === 1 ? "file" : "files"}`
                  : "Upload"}
            </button>
          </>
        )}
      </div>
    </section>
  );
}

type RowState = BatchFileStatus["status"] | "selected";
interface Row {
  name: string;
  size?: number;
  state: RowState;
  note: string | null;
}

function pendingRow(filename: string): BatchFileStatus {
  return { filename, status: "uploading", rows_inserted: null, message: null };
}

const primaryButton =
  "rounded-lg bg-ink px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-ink/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ledger disabled:cursor-not-allowed disabled:bg-ink/25";
const secondaryButton =
  "rounded-lg px-4 py-2.5 text-sm font-medium text-ink transition-colors hover:bg-paper focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ledger";

function FileRow({ row, onRemove }: { row: Row; onRemove?: () => void }) {
  const invalid = row.state === "selected" && row.note;
  return (
    <li className="flex items-center gap-3 py-3">
      <StateMark state={invalid ? "failed" : row.state} />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2">
          <p className="truncate text-sm font-medium">{row.name}</p>
          {row.size !== undefined && <span className="shrink-0 text-xs text-muted">{formatSize(row.size)}</span>}
        </div>
        {row.note && (
          <p className={`mt-0.5 text-xs ${row.state === "failed" || invalid ? "text-alert" : "text-muted"}`}>{row.note}</p>
        )}
      </div>
      {row.state !== "selected" && <span className="shrink-0 text-xs font-medium text-muted">{STATE_LABEL[row.state]}</span>}
      {onRemove && (
        <button
          onClick={onRemove}
          aria-label={`Remove ${row.name}`}
          className="grid size-7 shrink-0 place-items-center rounded-md text-muted hover:bg-paper hover:text-ink focus-visible:outline-2 focus-visible:outline-ledger"
        >
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
        </button>
      )}
    </li>
  );
}

const STATE_LABEL: Record<BatchFileStatus["status"], string> = {
  uploading: "Uploading",
  processing: "Reading",
  done: "Done",
  failed: "Failed",
};

function StateMark({ state }: { state: RowState }) {
  const base = "grid size-6 shrink-0 place-items-center rounded-full";
  if (state === "done") {
    return (
      <span className={`${base} bg-ledger text-white motion-safe:animate-tick-in`}>
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
          <path d="M2.5 6.5l2.3 2.3L9.5 3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
    );
  }
  if (state === "failed") {
    return (
      <span className={`${base} bg-alert-soft text-alert`}>
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
          <path d="M2 2l6 6M8 2l-6 6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      </span>
    );
  }
  if (state === "uploading" || state === "processing") {
    return (
      <span className={base} aria-hidden="true">
        <span className="size-4 rounded-full border-2 border-rule border-t-ledger motion-safe:animate-spin" />
      </span>
    );
  }
  return (
    <span className={`${base} bg-paper text-muted`} aria-hidden="true">
      <svg width="12" height="14" viewBox="0 0 12 14">
        <path d="M2 1h5l3 3v9H2z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

const SIDE_TAG: Partial<Record<SideState, { label: string; className: string }>> = {
  uploading: { label: "Uploading", className: "bg-paper text-muted" },
  processing: { label: "Reading files", className: "bg-paper text-ink" },
  waiting: { label: "Waiting for statement", className: "bg-amber-soft text-amber" },
  done: { label: "Done", className: "bg-ledger-soft text-ledger" },
  failed: { label: "Needs attention", className: "bg-alert-soft text-alert" },
};

function SideTag({ state }: { state: SideState }) {
  const tag = SIDE_TAG[state];
  if (!tag) return null;
  return <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ${tag.className}`}>{tag.label}</span>;
}

function UploadGlyph() {
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" className="text-muted" aria-hidden="true">
      <path d="M14 18V5m0 0l-5 5m5-5l5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M5 17v4a2 2 0 002 2h14a2 2 0 002-2v-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
