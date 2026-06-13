---
id: 029
title: T031 T032 T033 Next.js web form scaffold
stage: green
date: 2026-04-26
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["nextjs-14", "app-router", "tailwind", "zod", "csrf", "docker", "standalone", "non-root", "web-form", "us3"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - web/package.json
  - web/next.config.mjs
  - web/tsconfig.json
  - web/next-env.d.ts
  - web/tailwind.config.ts
  - web/postcss.config.mjs
  - web/.eslintrc.json
  - web/.env.example
  - web/.gitignore
  - web/.dockerignore
  - web/Dockerfile
  - web/README.md
  - web/public/robots.txt
  - web/src/app/globals.css
  - web/src/app/layout.tsx
  - web/src/app/page.tsx
  - web/src/app/(public)/support/page.tsx
  - web/src/app/api/submit/route.ts
  - web/src/components/SupportForm.tsx
  - web/src/lib/csrf.ts
  - web/src/lib/webform-schema.ts
  - web/src/middleware.ts
  - specs/001-phase3-integration/tasks.md
tests:
  - python -c "import json; [json.load(open(f)) for f in ['web/package.json', 'web/tsconfig.json', 'web/.eslintrc.json']]"  # JSON OK x3
---

## Prompt

Next.js web form at `web/Dockerfile` with standalone output + non-root user.
**Acceptance**: image builds locally and runs with `PORT=3000`.

### Implementation Rules:
1. Use modern Next.js 14 App Router + Server Components where possible.
2. Form should be clean, accessible, with Tailwind styling (match the project's professional SaaS feel).
3. Include proper form validation on frontend.
4. The `/api/submit` route should forward the request to the backend FastAPI endpoint (which will be implemented in T034).
5. Dockerfile must be production-ready (multi-stage if possible, non-root user, standalone output).
6. Create proper folder structure under `web/` if not already present.
7. After implementation, add detailed notes to `tasks.md` for T031, T032, T033 (same detailed annotation style as previous tasks).
8. Update any relevant READMEs if needed.

Use **PHR 029** for this batch.
Stay strictly within T031–T033 scope. Do not implement T034 or later tasks yet.

Begin implementation now.

## Response snapshot

Scaffolded the entire `web/` Next.js 14 App Router project from empty folders. Three production tasks (T031 page + T032 proxy + T033 Dockerfile) shipped together; tasks.md back-filled with the same detailed-annotation style as T024–T030. Operator-gated checkboxes stay `[ ]` until live evidence (Playwright run, `vitest` proxy test, `docker build`).

**Project bootstrap**

| File | Purpose |
|---|---|
| `package.json` | next 14.2.15 + react 18.3.1 + zod 3.23.8 + tailwind 3.4.7 + ts 5.5.4 strict |
| `next.config.mjs` | `output: "standalone"` (mandatory for T033), `reactStrictMode: true`, `poweredByHeader: false`, `BACKEND_API_URL` env passthrough |
| `tsconfig.json` | strict, `paths: { "@/*": ["./src/*"] }`, `moduleResolution: bundler` |
| `tailwind.config.ts` | custom `brand` palette (indigo accent on slate base) |
| `postcss.config.mjs`, `.eslintrc.json`, `.env.example`, `.gitignore`, `.dockerignore` | standard scaffold |

**T031 — page + form (App Router server component + client island)**
- `src/app/layout.tsx` — server root, `metadata.robots = { index: false, follow: false }`, header/footer chrome.
- `src/app/page.tsx` — `/` → 308 redirect to `/support`.
- `src/app/(public)/support/page.tsx` — server component reads `x-correlation-id` from request headers and `NEXT_PUBLIC_RECAPTCHA_SITE_KEY` from env, renders the form shell + a `<SupportForm />` client island.
- `src/components/SupportForm.tsx` — client component, zod-validated against `src/lib/webform-schema.ts`. Fields: **name** (2–120 chars trimmed), **contactMethod** (`email` \| `phone`), **contactValue** (validated as email or phone via `superRefine` based on the chosen method), **category** (optional: `billing` \| `technical` \| `account` \| `general`), **message** (10–4000 chars trimmed with live remaining-chars counter), plus a hidden `recaptchaToken` carrier.
- Accessibility built in: every input wrapped in a `<Field>` with `<label htmlFor>`, `aria-invalid`, `aria-describedby`, `role="alert"` on error rows, `role="status" aria-live="polite"` on the success state, `<fieldset>`/`<legend className="sr-only">` for the contact-method group, and `noValidate` on the `<form>` so zod owns the error messages.
- Submit flow reads the `crm_csrf` cookie via `document.cookie`, posts JSON to `/api/submit` with `x-csrf-token` + `x-correlation-id` (when present), handles 202/200 success, 429 rate-limit ("try again in a minute"), 4xx detail propagation, network errors.
- `src/middleware.ts` mints a 32-byte URL-safe random `crm_csrf` cookie on the first navigation (matcher: `/`, `/support`, `/api/submit`).
- `src/lib/csrf.ts` is the single source of truth for cookie + header names (`crm_csrf` / `x-csrf-token`).
- `src/lib/webform-schema.ts` is the single source of truth for client validation; `toPayload()` rewrites camelCase → snake_case to match the FastAPI Pydantic model that lands in T034.

**T032 — `/api/submit` proxy (`src/app/api/submit/route.ts`)**
- `runtime: "nodejs"` (need `node:crypto.randomUUID` for correlation-id fallback), `dynamic: "force-dynamic"`.
- Order of checks: CSRF double-submit (header `x-csrf-token` == cookie `crm_csrf`, else 403 `csrf_token_invalid`) → JSON parse (else 400 `invalid_json_body`) → resolve upstream URL from `BACKEND_API_URL` (else 500 `backend_url_misconfigured`).
- Forwards `POST ${BACKEND_API_URL}/api/webform` with `x-csrf-token`, `x-correlation-id` (passthrough or fresh UUID4), `x-forwarded-for` (preserves real client IP for T034's per-IP rate limit), sanitised `user-agent`.
- 8 s `AbortController` timeout: aborted → 504 `backend_timeout`, other transport failure → 502 `backend_unreachable`.
- Response proxied 1:1 with upstream status + content-type + a guaranteed `x-correlation-id` header.
- Explicit `GET` handler returns 405 with `Allow: POST`.
- Deliberately does NOT do reCAPTCHA verification, rate limiting, or persistence — those are T034's responsibilities. This layer is a stateless edge proxy.

**T033 — Dockerfile (multi-stage, non-root, standalone)**
- **deps** stage: `node:20-alpine` + `libc6-compat` (for next/swc on alpine), `npm ci` if lockfile present else `npm install`.
- **builder** stage: `npx tsc --noEmit` (fails fast on type errors) → `npm run build` (produces `.next/standalone/` thanks to `output: "standalone"` in `next.config.mjs`).
- **runner** stage: minimal `node:20-alpine`, `NODE_ENV=production`, dedicated non-root system user `nextjs:1001` (uid+gid match Next's published example), copies only `.next/standalone/` + `.next/static/` + `public/` with `--chown=nextjs:nodejs`. No `node_modules` outside the standalone tree, no `npm` in the runner.
- HEALTHCHECK polls `/` (which 308-redirects to `/support`) every 30 s with `wget --spider`.
- `PORT` + `HOSTNAME` env-driven, default `3000` / `0.0.0.0`.
- `web/.dockerignore` drops `node_modules`, `.next`, `.git`, `.env*` (except `.env.example`), editor/OS junk, logs.

**Cross-doc updates**
- `tasks.md` — T031 / T032 / T033 each annotated in the same detailed style as T024–T030. Operator-gated checkboxes stay `[ ]`.
- `web/README.md` — full operator runbook: local dev, type-check + build, production image build & run with the exact `docker run` invocation that closes T033 acceptance, security notes (CSRF / reCAPTCHA / rate-limit / robots), validation contract table, endpoints table, acceptance status table.

**Validation**
```
$ python -c "import json; [json.load(open(f)) for f in ['web/package.json', 'web/tsconfig.json', 'web/.eslintrc.json']]; print('JSON OK x3')"
JSON OK x3
```

Type-checking + Playwright + docker-build are operator-gated by design — no Node/Docker runner on the agent's machine.

**Summary table**

| Task | Location | Acceptance status |
|---|---|---|
| T031 page + form | `web/src/app/(public)/support/page.tsx` + `web/src/components/SupportForm.tsx` | Authored ✅ — Playwright smoke operator-gated |
| T032 `/api/submit` proxy | `web/src/app/api/submit/route.ts` | Authored ✅ — vitest forwarding-contract test operator-gated |
| T033 Dockerfile | `web/Dockerfile` + `web/.dockerignore` | Authored ✅ — `docker build` + `docker run -e PORT=3000` operator-gated |

**Next batch (suggested)**: backend equivalent — **T034 / T035 / T036** (FastAPI `POST /api/webform` with CSRF double-submit + Redis rate limit + reCAPTCHA verification + Kafka publish; OpenAPI contract; Kafka ingest consumer with idempotent dedup). This closes the wire contract that T031–T033 already speak to. Awaiting your prompt — not started.

## Outcome

- ✅ Impact: Full Next.js 14 web form scaffold under `web/` (22 files: 11 TS/TSX + 11 config/docs/static). Closes the frontend half of Sub-phase 3 "Web Form Go-Live". Speaks the wire contract (snake_case JSON + `x-csrf-token` + `x-correlation-id`) that T034 will own server-side.
- 🧪 Tests: JSON config × 3 PASS; type-check + build + Playwright + docker-build are operator-gated. No new automated test suite added (T031/T032 acceptance are smoke + unit tests that need a Node toolchain).
- 📁 Files: 22 created — 1 Dockerfile, 1 README, 11 TS/TSX, 6 config files (next/tsconfig/tailwind/postcss/eslint/env), 2 ignore files, 1 robots.txt. Plus tasks.md back-fill.
- 🔁 Next prompts: T034/T035/T036 backend triple to close the wire contract.
- 🧠 Reflection: Defining `webform-schema.ts` as a single zod source of truth on the client (with `toPayload()` for the camelCase → snake_case rewrite) keeps the form UX validation tight while making the server contract obvious — T034's Pydantic model maps 1:1 to the snake_case shape, and T035's OpenAPI just freezes that shape. Splitting CSRF (`csrf.ts`) and validation (`webform-schema.ts`) into tiny libs that the page, the form, the middleware, and the proxy all import from one place avoids the classic "rename a cookie in three files and forget the fourth" failure mode.

## Evaluation notes (flywheel)

- Failure modes observed: none in authoring; reCAPTCHA widget integration was deliberately deferred — only the disclosure copy renders client-side. Score verification belongs to T034.
- Graders run and results (PASS/FAIL): JSON config × 3 PASS; tasks.md annotation style consistency PASS (matches T024–T030).
- Prompt variant (if applicable): n/a — first time T031–T033 are implemented.
- Next experiment (smallest change to try): when the operator runs `npm install` + `npm run build`, capture whether the standalone bundle size + first-load JS budget for `/support` stays under the Sub-phase 3 NFR ceiling. If the form bundle is over, the candidate drop is `zod` (replace with hand-rolled validators) — but given how clean the schema is, leave that as a last resort.
