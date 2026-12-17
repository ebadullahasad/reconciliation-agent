import type { Metadata } from "next";
import { Bricolage_Grotesque, IBM_Plex_Sans } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const bricolage = Bricolage_Grotesque({
  variable: "--font-bricolage",
  subsets: ["latin"],
  weight: ["500", "700"],
});

const plex = IBM_Plex_Sans({
  variable: "--font-plex",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

export const metadata: Metadata = {
  title: "ReconAgent",
  description: "Match bank statements to invoices",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${bricolage.variable} ${plex.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col font-sans">
        <header className="border-b border-rule/80">
          <nav className="mx-auto flex w-full max-w-6xl items-center gap-8 px-6 py-5">
            <Link href="/upload" className="flex items-center gap-2.5 rounded-md outline-offset-4 focus-visible:outline-2 focus-visible:outline-ledger">
              <Logo />
              <span className="font-display text-lg font-bold tracking-tight">ReconAgent</span>
            </Link>
            <Link
              href="/upload"
              className="text-sm font-medium text-ink outline-offset-4 focus-visible:outline-2 focus-visible:outline-ledger"
            >
              Upload
            </Link>
          </nav>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-6 pb-20 pt-12 md:pt-16">{children}</main>
      </body>
    </html>
  );
}

// Two columns joined by a tick: the reconciliation mark.
function Logo() {
  return (
    <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
      <rect x="1" y="3" width="9" height="20" rx="2.5" fill="none" stroke="currentColor" strokeWidth="2" />
      <rect x="16" y="3" width="9" height="20" rx="2.5" fill="none" stroke="currentColor" strokeWidth="2" />
      <path d="M8.5 13.5l3.5 3.5 6-8" fill="none" stroke="var(--color-ledger)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
