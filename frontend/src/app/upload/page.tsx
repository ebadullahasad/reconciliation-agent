import { ReconcileWorkspace } from "@/components/upload/ReconcileWorkspace";

export default function UploadPage() {
  return (
    <div>
      <div className="max-w-2xl">
        <h1 className="font-display text-4xl font-bold leading-[1.05] tracking-tight text-balance md:text-5xl">
          Match your bank statement to your invoices.
        </h1>
        <p className="mt-4 max-w-xl text-base leading-relaxed text-muted md:text-lg">
          Each invoice is paired with the payment that settled it. Anything that doesn&apos;t line up
          is flagged for you to review.
        </p>
      </div>
      <div className="mt-12">
        <ReconcileWorkspace />
      </div>
    </div>
  );
}
