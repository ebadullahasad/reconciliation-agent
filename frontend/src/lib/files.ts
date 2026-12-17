import type { Category } from "./types";

// Same limits as the backend (schemas.py, s3_client.py). Checking here first
// gives the user a clear message before anything is sent.
export const MAX_FILES_PER_BATCH = 20;
export const MAX_FILE_BYTES = 10 * 1024 * 1024;
const SAFE_FILENAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/;

export const ALLOWED_EXTENSIONS: Record<Category, string[]> = {
  invoice: [".csv", ".pdf"],
  statement: [".csv", ".pdf"],
};

// Browsers disagree on file.type for CSV (Windows often says
// "application/vnd.ms-excel"), so derive it from the extension instead.
const CONTENT_TYPE_BY_EXTENSION: Record<string, string> = {
  ".csv": "text/csv",
  ".pdf": "application/pdf",
};

export function extensionOf(filename: string): string {
  const dot = filename.lastIndexOf(".");
  return dot <= 0 ? "" : filename.slice(dot).toLowerCase();
}

export function contentTypeFor(filename: string): string {
  return CONTENT_TYPE_BY_EXTENSION[extensionOf(filename)] ?? "application/octet-stream";
}

/** Returns a problem with this file, or null if it can be uploaded. */
export function checkFile(file: File, category: Category): string | null {
  const allowed = ALLOWED_EXTENSIONS[category];
  if (!allowed.includes(extensionOf(file.name))) {
    return `Only ${allowed.join(", ")} files are accepted here.`;
  }
  if (!SAFE_FILENAME.test(file.name)) {
    return "Rename the file: use only letters, digits, '_', '-' and '.' (no spaces), at most 100 characters.";
  }
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_FILE_BYTES) return "The file is larger than 10 MB.";
  return null;
}
