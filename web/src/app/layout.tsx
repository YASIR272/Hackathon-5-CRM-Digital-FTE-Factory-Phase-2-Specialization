import type { Metadata } from "next";
import { cookies } from "next/headers";
import "./globals.css";
import { CSRF_COOKIE, newCsrfToken } from "@/lib/csrf";

export const metadata: Metadata = {
  title: "CRM Support",
  description: "Contact CRM support — we'll route your request to the right team.",
  robots: { index: false, follow: false },
};

// Root layout. Server component. Mints a CSRF token on first hit so the
// public form (T031) and the /api/submit handler (T032) can implement
// double-submit-cookie checks against the FastAPI backend (T034).
export default function RootLayout({ children }: { children: React.ReactNode }) {
  const jar = cookies();
  if (!jar.get(CSRF_COOKIE)) {
    // `cookies()` is read-only in layouts (Next 14 limitation). The first
    // request without a token therefore relies on /api/submit to set one
    // on its 4xx response, OR a middleware can issue it pre-render. Kept
    // minimal here — middleware lives in `src/middleware.ts`.
  }

  return (
    <html lang="en">
      <body className="min-h-screen">
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-3xl items-center justify-between px-6 py-4">
            <span className="text-lg font-semibold tracking-tight text-slate-900">
              CRM <span className="text-brand-600">Support</span>
            </span>
            <span className="text-xs text-slate-500">staging</span>
          </div>
        </header>
        <main className="mx-auto max-w-3xl px-6 py-10">{children}</main>
        <footer className="mx-auto max-w-3xl px-6 py-8 text-center text-xs text-slate-400">
          Powered by CRM Phase 3 · responses typically arrive within one business day.
        </footer>
      </body>
    </html>
  );
}

// Helper kept here for symmetry with the middleware import path. The
// middleware actually mints the cookie; layouts cannot mutate cookies in
// Next 14.
export const _newCsrfToken = newCsrfToken;
