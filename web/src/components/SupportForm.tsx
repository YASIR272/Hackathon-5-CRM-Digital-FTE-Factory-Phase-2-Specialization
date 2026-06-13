"use client";

import { useMemo, useState } from "react";
import {
  CATEGORIES,
  CONTACT_METHODS,
  toPayload,
  webFormSchema,
  type ContactMethod,
  type Category,
  type WebFormInput,
} from "@/lib/webform-schema";
import { CSRF_COOKIE } from "@/lib/csrf";

type FieldErrors = Partial<Record<keyof WebFormInput, string>>;

type Status =
  | { kind: "idle" }
  | { kind: "submitting" }
  | { kind: "success"; ticketId?: string }
  | { kind: "error"; message: string };

const initial: WebFormInput = {
  name: "",
  contactMethod: "email",
  contactValue: "",
  category: undefined,
  message: "",
  recaptchaToken: undefined,
};

function readCsrfCookie(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${CSRF_COOKIE}=`));
  return match ? decodeURIComponent(match.slice(CSRF_COOKIE.length + 1)) : "";
}

interface Props {
  correlationId: string | null;
  recaptchaSiteKey: string;
}

export default function SupportForm({ correlationId, recaptchaSiteKey }: Props) {
  const [values, setValues] = useState<WebFormInput>(initial);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [status, setStatus] = useState<Status>({ kind: "idle" });

  const remaining = useMemo(() => 4000 - values.message.length, [values.message]);
  const submitting = status.kind === "submitting";

  function update<K extends keyof WebFormInput>(key: K, val: WebFormInput[K]) {
    setValues((prev) => ({ ...prev, [key]: val }));
    setErrors((prev) => ({ ...prev, [key]: undefined }));
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setStatus({ kind: "submitting" });

    const parsed = webFormSchema.safeParse(values);
    if (!parsed.success) {
      const next: FieldErrors = {};
      for (const issue of parsed.error.issues) {
        const k = issue.path[0] as keyof WebFormInput | undefined;
        if (k && !next[k]) next[k] = issue.message;
      }
      setErrors(next);
      setStatus({ kind: "idle" });
      return;
    }

    try {
      const csrf = readCsrfCookie();
      const res = await fetch("/api/submit", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-csrf-token": csrf,
          ...(correlationId ? { "x-correlation-id": correlationId } : {}),
        },
        body: JSON.stringify(toPayload(parsed.data)),
      });

      if (res.status === 202 || res.ok) {
        const body = (await res.json().catch(() => ({}))) as { ticket_id?: string };
        setStatus({ kind: "success", ticketId: body.ticket_id });
        setValues(initial);
        return;
      }

      const detail = await res
        .json()
        .then((b: { detail?: string }) => b.detail)
        .catch(() => undefined);
      setStatus({
        kind: "error",
        message:
          detail ??
          (res.status === 429
            ? "Too many requests — please try again in a minute."
            : "Submission failed. Please try again."),
      });
    } catch {
      setStatus({
        kind: "error",
        message: "Network error — check your connection and try again.",
      });
    }
  }

  if (status.kind === "success") {
    return (
      <div
        role="status"
        aria-live="polite"
        className="rounded-xl border border-emerald-200 bg-emerald-50 p-5 text-emerald-900"
      >
        <p className="font-medium">Thanks — we got it.</p>
        <p className="mt-1 text-sm">
          {status.ticketId
            ? `Reference: ${status.ticketId}. We'll reply via your chosen contact method.`
            : "We'll reply via your chosen contact method. Reference id will arrive in your confirmation."}
        </p>
        <button
          type="button"
          onClick={() => setStatus({ kind: "idle" })}
          className="mt-3 text-sm font-medium text-emerald-700 underline underline-offset-2"
        >
          Submit another request
        </button>
      </div>
    );
  }

  return (
    <form
      onSubmit={onSubmit}
      noValidate
      className="space-y-5"
      aria-describedby={status.kind === "error" ? "form-error" : undefined}
    >
      {status.kind === "error" && (
        <div
          id="form-error"
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {status.message}
        </div>
      )}

      <Field
        label="Your name"
        htmlFor="name"
        error={errors.name}
        required
      >
        <input
          id="name"
          type="text"
          autoComplete="name"
          required
          value={values.name}
          onChange={(e) => update("name", e.target.value)}
          aria-invalid={!!errors.name}
          aria-describedby={errors.name ? "name-error" : undefined}
          className={inputClass(!!errors.name)}
        />
      </Field>

      <fieldset className="grid gap-4 sm:grid-cols-[160px_1fr]">
        <legend className="sr-only">Contact method</legend>
        <Field
          label="Contact via"
          htmlFor="contactMethod"
          error={errors.contactMethod}
          required
        >
          <select
            id="contactMethod"
            value={values.contactMethod}
            onChange={(e) => update("contactMethod", e.target.value as ContactMethod)}
            className={inputClass(!!errors.contactMethod)}
          >
            {CONTACT_METHODS.map((m) => (
              <option key={m} value={m}>
                {m === "email" ? "Email" : "Phone"}
              </option>
            ))}
          </select>
        </Field>
        <Field
          label={values.contactMethod === "email" ? "Email address" : "Phone number"}
          htmlFor="contactValue"
          error={errors.contactValue}
          required
        >
          <input
            id="contactValue"
            type={values.contactMethod === "email" ? "email" : "tel"}
            inputMode={values.contactMethod === "email" ? "email" : "tel"}
            autoComplete={values.contactMethod === "email" ? "email" : "tel"}
            required
            value={values.contactValue}
            onChange={(e) => update("contactValue", e.target.value)}
            aria-invalid={!!errors.contactValue}
            className={inputClass(!!errors.contactValue)}
          />
        </Field>
      </fieldset>

      <Field
        label="Category"
        htmlFor="category"
        error={errors.category}
        hint="Optional — helps us route faster."
      >
        <select
          id="category"
          value={values.category ?? ""}
          onChange={(e) =>
            update(
              "category",
              (e.target.value || undefined) as Category | undefined,
            )
          }
          className={inputClass(false)}
        >
          <option value="">Pick a category</option>
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c[0].toUpperCase() + c.slice(1)}
            </option>
          ))}
        </select>
      </Field>

      <Field
        label="How can we help?"
        htmlFor="message"
        error={errors.message}
        required
        hint={`${remaining} characters left`}
      >
        <textarea
          id="message"
          required
          rows={6}
          maxLength={4000}
          value={values.message}
          onChange={(e) => update("message", e.target.value)}
          aria-invalid={!!errors.message}
          className={inputClass(!!errors.message) + " resize-y"}
        />
      </Field>

      {/* reCAPTCHA hook-point — actual widget wiring lives behind the
          NEXT_PUBLIC_RECAPTCHA_SITE_KEY env. Server-side score check
          (>0.5) happens in T034. */}
      {recaptchaSiteKey && (
        <p className="text-xs text-slate-500">
          This site is protected by reCAPTCHA — your submission helps us keep
          spam out.
        </p>
      )}

      <div className="flex items-center justify-between gap-4">
        <p className="text-xs text-slate-500">
          {correlationId ? (
            <>
              Reference id: <span className="font-mono">{correlationId}</span>
            </>
          ) : (
            <>We'll generate a reference id once your request lands.</>
          )}
        </p>
        <button
          type="submit"
          disabled={submitting}
          className="inline-flex items-center justify-center rounded-lg bg-brand-600 px-5 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {submitting ? "Sending…" : "Send request"}
        </button>
      </div>
    </form>
  );
}

function Field({
  label,
  htmlFor,
  required,
  error,
  hint,
  children,
}: {
  label: string;
  htmlFor: string;
  required?: boolean;
  error?: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={htmlFor} className="block text-sm font-medium text-slate-800">
        {label}
        {required && <span className="ml-0.5 text-rose-500">*</span>}
      </label>
      {children}
      {error ? (
        <p id={`${htmlFor}-error`} role="alert" className="text-xs text-rose-600">
          {error}
        </p>
      ) : hint ? (
        <p className="text-xs text-slate-500">{hint}</p>
      ) : null}
    </div>
  );
}

function inputClass(invalid: boolean): string {
  return [
    "block w-full rounded-lg border bg-white px-3 py-2 text-sm shadow-sm",
    "placeholder:text-slate-400 transition focus:outline-none",
    invalid
      ? "border-rose-300 focus:border-rose-400 focus:ring-2 focus:ring-rose-200"
      : "border-slate-300 focus:border-brand-500 focus:ring-2 focus:ring-brand-100",
  ].join(" ");
}
