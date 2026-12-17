// Mirrors backend/app/schemas.py. Change both together.

export type Category = "invoice" | "statement";

// POST /upload/request-urls
export interface FileSpec {
  filename: string;
  content_type: string;
}

export interface PresignedBatchRequest {
  category: Category;
  files: FileSpec[];
}

export interface PresignedUpload {
  filename: string;
  object_key: string;
  upload_url: string;
  upload_fields: Record<string, string>;
}

export interface PresignedBatchResponse {
  batch_id: string;
  files: PresignedUpload[];
}

// GET /upload/batches/{batch_id}
export interface BatchFileStatus {
  filename: string;
  status: "uploading" | "processing" | "done" | "failed";
  rows_inserted: number | null;
  message: string | null;
}

export interface BatchStatusResponse {
  batch_id: string;
  category: Category;
  status: "processing" | "action_required" | "done" | "failed";
  message: string | null;
  finished: boolean; // true on done/failed: stop polling
  total: number;
  failed: number;
  files: BatchFileStatus[];
}

// GET /reconcile/results
export interface Transaction {
  id: number;
  date: string; // ISO date
  description: string;
  amount: number;
  reference: string | null;
}

export interface Invoice {
  id: number;
  invoice_number: string;
  invoice_date: string; // ISO date
  amount: number;
  customer_name: string | null;
  source: string;
}

export interface ReconciliationResult {
  id: number;
  status: string;
  review_status: string;
  confidence: string | null;
  possible_reasons: string | null;
  invoice: Invoice;
  transaction: Transaction | null;
}
