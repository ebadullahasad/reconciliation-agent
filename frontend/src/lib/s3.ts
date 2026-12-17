import type { PresignedUpload } from "./types";

/**
 * Send one file straight to S3 with the presigned POST from the backend.
 * The file never passes through our servers.
 */
export async function uploadToS3(target: PresignedUpload, file: File): Promise<void> {
  const form = new FormData();
  // S3 requires the signed fields first and the file last.
  for (const [key, value] of Object.entries(target.upload_fields)) {
    form.append(key, value);
  }
  form.append("file", file);

  let res: Response;
  try {
    res = await fetch(target.upload_url, { method: "POST", body: form });
  } catch {
    // Network failure, or the bucket's CORS rule does not allow this site.
    throw new Error("Could not reach storage. Check your connection and try again.");
  }
  if (!res.ok) {
    // S3 answers errors in XML: <Error><Message>...</Message></Error>
    const xml = await res.text().catch(() => "");
    const message = xml.match(/<Message>(.*?)<\/Message>/)?.[1];
    throw new Error(message ?? `Storage rejected the file (${res.status}).`);
  }
}
