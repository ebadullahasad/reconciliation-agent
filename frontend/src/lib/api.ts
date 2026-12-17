import type {
  BatchStatusResponse,
  PresignedBatchRequest,
  PresignedBatchResponse,
  ReconciliationResult,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    super(typeof detail === "string" ? detail : `Request failed (${status})`);
  }
}

// Every backend call goes through /api, which next.config.ts forwards to FastAPI.
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    // FastAPI puts errors under "detail" (a string, or our {message, files} object).
    throw new ApiError(res.status, body?.detail ?? body);
  }
  return body as T;
}

export function requestUploadUrls(payload: PresignedBatchRequest) {
  return request<PresignedBatchResponse>("/upload/request-urls", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getBatchStatus(batchId: string) {
  return request<BatchStatusResponse>(`/upload/batches/${encodeURIComponent(batchId)}`);
}

export function getResults() {
  return request<ReconciliationResult[]>("/reconcile/results");
}

/** Turn any error from the calls above into one line for the user. */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail as
      | string
      | { message?: string; files?: { filename: string; error: string }[] }
      | { msg: string }[]
      | null;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; "); // 422 from FastAPI
    if (detail?.files?.length) {
      return detail.files.map((f) => `${f.filename}: ${f.error}`).join("; ");
    }
    if (detail?.message) return detail.message;
  }
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}
