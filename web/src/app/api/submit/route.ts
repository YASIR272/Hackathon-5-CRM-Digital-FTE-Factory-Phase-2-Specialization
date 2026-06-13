import { NextResponse, type NextRequest } from "next/server";
import { randomUUID } from "node:crypto";
import { CSRF_COOKIE, CSRF_HEADER } from "@/lib/csrf";

// T032 — Next.js API proxy. Forwards the public form payload to the
// FastAPI `/api/webform` endpoint that ships in T034.
//
// Responsibilities of this layer:
//   - Enforce double-submit-cookie CSRF (header `x-csrf-token` must equal
//     the `crm_csrf` cookie). The FastAPI side enforces it again — this is
//     defense-in-depth, not the only check.
//   - Propagate / mint the `x-correlation-id` so the cross-channel
//     observability contract (T026) holds from the very first hop.
//   - Forward the request body verbatim. Validation lives in T034 — this
//     layer must not silently rewrite fields.
//
// What this layer deliberately does NOT do:
//   - reCAPTCHA verification (T034 owns the score check against Google).
//   - Rate limiting (T034 owns Redis-backed limits — 20/IP/hr + 100/customer/hr).
//   - Persistence. This is a stateless edge proxy.

export const runtime = "nodejs"; // need node:crypto for randomUUID
export const dynamic = "force-dynamic";

const BACKEND_TIMEOUT_MS = 8_000;

function backendUrl(): string {
  const base = process.env.BACKEND_API_URL;
  if (!base) {
    throw new Error("BACKEND_API_URL is not configured");
  }
  return base.replace(/\/$/, "") + "/api/webform";
}

export async function POST(req: NextRequest): Promise<NextResponse> {
  const correlationId = req.headers.get("x-correlation-id") ?? randomUUID();

  // ── CSRF double-submit check ────────────────────────────────────────
  const headerToken = req.headers.get(CSRF_HEADER) ?? "";
  const cookieToken = req.cookies.get(CSRF_COOKIE)?.value ?? "";
  if (!headerToken || !cookieToken || headerToken !== cookieToken) {
    return jsonError(403, "csrf_token_invalid", correlationId);
  }

  // ── Body forward ────────────────────────────────────────────────────
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return jsonError(400, "invalid_json_body", correlationId);
  }

  let upstreamUrl: string;
  try {
    upstreamUrl = backendUrl();
  } catch {
    return jsonError(500, "backend_url_misconfigured", correlationId);
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), BACKEND_TIMEOUT_MS);

  try {
    const upstream = await fetch(upstreamUrl, {
      method: "POST",
      signal: controller.signal,
      headers: {
        "content-type": "application/json",
        // Pass the CSRF token through so the FastAPI side can
        // double-check (it owns the canonical session store).
        [CSRF_HEADER]: headerToken,
        "x-correlation-id": correlationId,
        "x-forwarded-for":
          req.headers.get("x-forwarded-for") ?? req.ip ?? "",
        "user-agent": req.headers.get("user-agent") ?? "crm-phase3-web/0.1",
      },
      body: JSON.stringify(body),
      cache: "no-store",
    });

    const text = await upstream.text();
    const out = new NextResponse(text, {
      status: upstream.status,
      headers: {
        "content-type":
          upstream.headers.get("content-type") ?? "application/json",
        "x-correlation-id": correlationId,
      },
    });
    return out;
  } catch (err) {
    const aborted = err instanceof Error && err.name === "AbortError";
    return jsonError(
      aborted ? 504 : 502,
      aborted ? "backend_timeout" : "backend_unreachable",
      correlationId,
    );
  } finally {
    clearTimeout(timer);
  }
}

// Reject anything that isn't a POST so the route never accidentally turns
// into a GET-with-body Frankenstein.
export async function GET() {
  return new NextResponse("Method Not Allowed", {
    status: 405,
    headers: { allow: "POST" },
  });
}

function jsonError(status: number, code: string, correlationId: string) {
  return NextResponse.json(
    { detail: code },
    {
      status,
      headers: { "x-correlation-id": correlationId },
    },
  );
}
