# `web/` — Next.js 14 web form (T031–T033)

Public support page that submits to the FastAPI backend (T034).
First channel of the Sub-phase 3 "Web Form Go-Live" milestone.

```
web/
├─ Dockerfile             # T033 — multi-stage, non-root, standalone output
├─ .dockerignore
├─ next.config.mjs        # output: "standalone" required for T033
├─ tailwind.config.ts
├─ tsconfig.json
├─ package.json           # next 14.2 + react 18 + zod 3
├─ public/
└─ src/
   ├─ middleware.ts        # mints crm_csrf cookie on first navigation
   ├─ lib/
   │   ├─ csrf.ts           # cookie name / header name / token minter
   │   └─ webform-schema.ts # zod validation; toPayload(input) → wire shape
   ├─ components/
   │   └─ SupportForm.tsx   # client form (zod-validated, accessible)
   └─ app/
       ├─ layout.tsx        # root server layout (header / footer / metadata)
       ├─ globals.css       # tailwind layers + base styles
       ├─ page.tsx          # /  → redirect to /support
       ├─ (public)/support/page.tsx   # T031 — server component, renders form
       └─ api/submit/route.ts          # T032 — proxy to FastAPI /api/webform
```

## Local development

```sh
cd web
cp .env.example .env.local       # set BACKEND_API_URL=http://localhost:8080
npm install
npm run dev                      # http://localhost:3000/support
```

## Type-check + build

```sh
npm run typecheck
npm run build
```

## Production image (T033 acceptance)

```sh
# From repo root:
docker build -t crm-phase3-web:dev web/

docker run --rm \
  -e PORT=3000 \
  -e BACKEND_API_URL=http://host.docker.internal:8080 \
  -p 3000:3000 \
  crm-phase3-web:dev
# → boots `node server.js` as uid 1001 / nextjs
# → http://localhost:3000/support renders
```

The image:

- Multi-stage (`deps` / `builder` / `runner`) so dev deps never reach the
  runtime layer.
- Runs as **non-root** (`nextjs:1001`).
- Uses Next's **standalone output** (`output: "standalone"` in
  `next.config.mjs`), so the runner contains only `server.js`,
  `.next/static/`, `public/`, and the trimmed `node_modules` Next bakes
  into the standalone tree. No `npm` in the runner.
- HEALTHCHECK polls `/` on `${PORT}` with `wget --spider`.
- Honours `PORT` and `HOSTNAME` from env so the same image runs on
  Kubernetes, Compose, or a bare `docker run` without rebuild.

## Endpoints exposed

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | 308 → `/support` |
| GET | `/support` | Public support page (T031). Server component renders the form shell + a client island for state. |
| POST | `/api/submit` | T032 — proxies to FastAPI `${BACKEND_API_URL}/api/webform`. Enforces CSRF double-submit (`x-csrf-token` header == `crm_csrf` cookie), propagates `x-correlation-id`, applies an 8 s upstream timeout. |

## Security notes

- **CSRF**: `src/middleware.ts` mints a 32-byte URL-safe random token in the
  `crm_csrf` cookie on the first navigation. The form reads it from
  `document.cookie` and echoes it back via `x-csrf-token`. The `/api/submit`
  proxy rejects mismatches with HTTP 403. The FastAPI side (T034) will run
  the same check on top — this is defence-in-depth, not the only check.
- **reCAPTCHA**: collected client-side via `NEXT_PUBLIC_RECAPTCHA_SITE_KEY`
  (when set), forwarded as `recaptcha_token` in the JSON body. Score
  verification (>0.5) is **server-side only** in T034.
- **Rate limiting**: lives in T034 (Redis-backed, 20/IP/hr + 100/customer/hr).
  This proxy is intentionally stateless — it does not attempt local limiting.
- **Headers**: `next.config.mjs` sets `poweredByHeader: false` so we don't
  leak the framework. `metadata.robots = { index: false, follow: false }`
  + `public/robots.txt` keeps the staging form out of search indexes.

## Validation contract

`src/lib/webform-schema.ts` is the **single source of truth** on the
client side. The `webFormSchema` zod schema validates:

| Field | Rule |
|---|---|
| `name` | trimmed, 2–120 chars |
| `contactMethod` | `email` \| `phone` |
| `contactValue` | email-shaped (RFC) or phone-shaped (`^\+?[0-9 ()-]{7,20}$`) — picks based on `contactMethod` |
| `category` | optional; one of `billing` / `technical` / `account` / `general` |
| `message` | trimmed, 10–4000 chars |
| `recaptchaToken` | optional in dev, required in prod (enforced server-side) |

`toPayload()` rewrites camelCase → snake_case to match the FastAPI
Pydantic model that lands in T034. The OpenAPI contract that ships in
T035 will be the authoritative wire definition.

## Acceptance status

| Task | Status |
|---|---|
| T031 — page + form | ✅ Authored — Playwright smoke (`web/tests/`) is operator-gated |
| T032 — `/api/submit` proxy | ✅ Authored — unit test for forwarding contract is operator-gated |
| T033 — Dockerfile | ✅ Authored — `docker build` + `docker run -e PORT=3000` is operator-gated |

Live acceptance gates flip once an operator has Node 20 + Docker locally
and runs the documented commands.
