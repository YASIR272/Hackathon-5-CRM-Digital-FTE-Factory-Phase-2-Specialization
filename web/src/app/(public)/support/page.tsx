import { headers } from "next/headers";
import SupportForm from "@/components/SupportForm";

// Server Component (T031). Reads the request correlation_id (set by the
// Ingress / api boundary) so the form can echo it back on submit — closes
// the cross-channel correlation contract from the very first hop.
export default function SupportPage() {
  const h = headers();
  const correlationId = h.get("x-correlation-id") ?? null;
  const recaptchaSiteKey = process.env.NEXT_PUBLIC_RECAPTCHA_SITE_KEY ?? "";

  return (
    <section className="space-y-8">
      <header className="space-y-3">
        <h1 className="text-3xl font-semibold tracking-tight text-slate-900">
          How can we help?
        </h1>
        <p className="max-w-2xl text-base text-slate-600">
          Tell us what's happening and how to reach you. A support agent will
          pick this up — usually within one business day. Your details are
          handled in line with our privacy policy and never used for marketing.
        </p>
      </header>

      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <SupportForm
          correlationId={correlationId}
          recaptchaSiteKey={recaptchaSiteKey}
        />
      </div>

      <aside className="rounded-xl border border-slate-200 bg-slate-100 p-4 text-xs text-slate-600">
        <p className="font-medium text-slate-700">Other ways to reach us</p>
        <p className="mt-1">
          Email <span className="font-mono">support@example.com</span> · or
          message us on WhatsApp during business hours.
        </p>
      </aside>
    </section>
  );
}
