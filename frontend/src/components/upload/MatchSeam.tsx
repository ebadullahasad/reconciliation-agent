import type { SideState } from "./sideState";

type SeamState = "idle" | "half" | "working" | "waiting" | "matched" | "attention";

function seamFor(statement: SideState, invoices: SideState): { state: SeamState; text: string } {
  if (invoices === "done") return { state: "matched", text: "Matching complete" };
  if (statement === "failed" || invoices === "failed") {
    return { state: "attention", text: "A file needs attention" };
  }
  if (invoices === "processing" && statement !== "uploading" && statement !== "processing") {
    return { state: "working", text: "Matching invoices to payments" };
  }
  if (["uploading", "processing"].includes(statement) || ["uploading", "processing"].includes(invoices)) {
    return { state: "working", text: "Reading your files" };
  }
  if (invoices === "waiting") return { state: "waiting", text: "Add a bank statement to start matching" };
  if (statement === "done") return { state: "half", text: "Statement is in. Add invoices to match." };
  return { state: "idle", text: "Add both to start matching" };
}

const NODE: Record<SeamState, string> = {
  idle: "border-rule bg-surface text-muted",
  half: "border-ledger/40 bg-surface text-ledger",
  working: "border-ink bg-surface text-ink",
  waiting: "border-amber/50 bg-amber-soft text-amber",
  matched: "border-ledger bg-ledger text-white",
  attention: "border-alert/50 bg-alert-soft text-alert",
};

/** The line between the two sides of the ledger, showing whether they've been tied. */
export function MatchSeam({ statement, invoices }: { statement: SideState; invoices: SideState }) {
  const { state, text } = seamFor(statement, invoices);
  const lineColor = state === "matched" ? "text-ledger" : state === "working" ? "text-ink" : "text-rule";

  return (
    <div className="relative flex items-center justify-center md:w-28 md:flex-col" role="status">
      <span
        aria-hidden="true"
        className={`seam-dashes absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 md:inset-x-auto md:inset-y-0 md:left-1/2 md:top-0 md:h-auto md:w-0.5 md:-translate-x-1/2 md:translate-y-0 ${lineColor} ${
          state === "working" ? "motion-safe:animate-seam-flow" : ""
        }`}
      />
      <div className="relative z-10 flex flex-col items-center gap-2 py-3">
        <span className={`grid size-12 place-items-center rounded-full border-2 transition-colors duration-300 ${NODE[state]}`}>
          <SeamIcon state={state} />
        </span>
        <span className="max-w-40 rounded bg-paper px-1.5 py-0.5 text-center text-xs font-medium leading-snug text-muted md:max-w-28">{text}</span>
      </div>
    </div>
  );
}

function SeamIcon({ state }: { state: SeamState }) {
  if (state === "matched") {
    return (
      <svg width="20" height="20" viewBox="0 0 20 20" className="motion-safe:animate-tick-in" aria-hidden="true">
        <path d="M4 10.5l4 4 8-9" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  if (state === "attention") {
    return (
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
        <path d="M10 5v6" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
        <circle cx="10" cy="14.5" r="1.3" fill="currentColor" />
      </svg>
    );
  }
  // Two halves meeting: one filled per side that's in.
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      <path d="M10 3a8 8 0 000 16z" fill={state === "idle" ? "none" : "currentColor"} stroke="currentColor" strokeWidth="1.6" />
      <path d="M12 3a8 8 0 010 16z" fill={state === "waiting" || state === "working" ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.6" />
    </svg>
  );
}
