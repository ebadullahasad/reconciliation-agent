"use client";

import { useCallback, useState } from "react";
import type { Category } from "@/lib/types";
import { MatchSeam } from "./MatchSeam";
import type { SideState } from "./sideState";
import { UploadCard } from "./UploadCard";

export function ReconcileWorkspace() {
  const [sides, setSides] = useState<Record<Category, SideState>>({
    statement: "empty",
    invoice: "empty",
  });

  const onStateChange = useCallback((category: Category, state: SideState) => {
    setSides((current) => (current[category] === state ? current : { ...current, [category]: state }));
  }, []);

  return (
    <div className="grid gap-2 md:grid-cols-[1fr_auto_1fr] md:gap-0">
      <UploadCard
        category="statement"
        title="Bank statement"
        hint="CSV or PDF, as exported from your bank."
        onStateChange={onStateChange}
      />
      <MatchSeam statement={sides.statement} invoices={sides.invoice} />
      <UploadCard
        category="invoice"
        title="Invoices"
        hint="CSV or PDF. Up to 20 files at once, 10 MB each."
        onStateChange={onStateChange}
      />
    </div>
  );
}
