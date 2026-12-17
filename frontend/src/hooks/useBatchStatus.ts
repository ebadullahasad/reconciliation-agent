"use client";

import { useEffect, useState } from "react";
import { describeError, getBatchStatus } from "@/lib/api";
import type { BatchStatusResponse } from "@/lib/types";

const POLL_MS = 2000;
// An invoice batch can wait a long time for a statement: check less often.
const WAITING_POLL_MS = 10000;

/** Polls GET /upload/batches/{id} until the batch is finished. */
export function useBatchStatus(batchId: string | null) {
  const [status, setStatus] = useState<BatchStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!batchId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function poll(id: string) {
      let delay = POLL_MS;
      try {
        const next = await getBatchStatus(id);
        if (cancelled) return;
        setStatus(next);
        setError(null);
        if (next.finished) return; // done or failed: stop polling
        if (next.status === "action_required") delay = WAITING_POLL_MS;
      } catch (e) {
        if (cancelled) return;
        setError(describeError(e)); // keep polling: it may be a passing hiccup
      }
      timer = setTimeout(() => poll(id), delay);
    }

    poll(batchId);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [batchId]);

  // Never show the previous batch's status while a new one loads.
  const current = status?.batch_id === batchId ? status : null;
  return { status: current, error: batchId ? error : null };
}
