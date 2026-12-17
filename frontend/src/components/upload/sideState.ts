import type { BatchStatusResponse } from "@/lib/types";

/** Where one side (statement or invoices) stands, for the seam between them. */
export type SideState = "empty" | "uploading" | "processing" | "waiting" | "done" | "failed";

export function sideStateFrom(
  phase: "idle" | "sending" | "tracking",
  status: BatchStatusResponse | null,
  allStorageFailed: boolean,
): SideState {
  if (phase === "idle") return "empty";
  if (allStorageFailed) return "failed";
  if (!status) return "uploading";
  switch (status.status) {
    case "done":
      return "done";
    case "failed":
      return "failed";
    case "action_required":
      return "waiting";
    default:
      return status.files.every((f) => f.status === "uploading") ? "uploading" : "processing";
  }
}
