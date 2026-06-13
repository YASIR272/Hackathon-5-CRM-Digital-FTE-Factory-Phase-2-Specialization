# T033 — Multi-stage Dockerfile for the Next.js 14 web form (T031/T032).
#
# Stages:
#   deps      → install production + dev deps (cached on package*.json only)
#   builder   → produce .next/standalone tree (next.config.mjs has
#               output: "standalone")
#   runner    → minimal runtime image, non-root user, no node_modules
#               outside the standalone bundle
#
# Acceptance for T033:
#   - `docker build -t crm-phase3-web:dev web/` succeeds.
#   - `docker run --rm -e PORT=3000 -p 3000:3000 crm-phase3-web:dev` boots
#     and serves /support on :3000 with HTTP 200.
#
# Why node:20-alpine:
#   - Matches the Node 20 LTS line that Next 14 supports.
#   - Alpine keeps the runner image under ~150 MB; the trade-off (musl
#     vs glibc) is fine for a stateless web tier with no native deps.

# ─────────────────────────────────────────────────────────────────────────
# Stage 1 — deps
# ─────────────────────────────────────────────────────────────────────────
FROM node:20-alpine AS deps
WORKDIR /app

# libc6-compat is occasionally needed by Next's swc binary on alpine.
RUN apk add --no-cache libc6-compat

# Copy lockfiles first so the layer caches on dep changes only.
COPY package.json package-lock.json* npm-shrinkwrap.json* ./
# Use `npm ci` if a lockfile exists, fall back to `npm install` for the
# bootstrap case before the lockfile lands.
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; \
    else npm install --no-audit --no-fund; fi

# ─────────────────────────────────────────────────────────────────────────
# Stage 2 — builder
# ─────────────────────────────────────────────────────────────────────────
FROM node:20-alpine AS builder
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

COPY --from=deps /app/node_modules ./node_modules
COPY . .

# Type-check before build so a bad PR cannot ship a broken type to the
# image registry.
RUN npx tsc --noEmit
RUN npm run build

# ─────────────────────────────────────────────────────────────────────────
# Stage 3 — runner (minimal, non-root)
# ─────────────────────────────────────────────────────────────────────────
FROM node:20-alpine AS runner
WORKDIR /app

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=3000
ENV HOSTNAME=0.0.0.0

# Create a dedicated non-root user. UID/GID 1001 matches Next's published
# example so volume mounts behave predictably. Never run Node as root.
RUN addgroup --system --gid 1001 nodejs \
    && adduser  --system --uid 1001 nextjs

# Standalone bundle = self-contained server. No node_modules left at the
# image root — only what's inside .next/standalone.
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static    ./.next/static
COPY --from=builder --chown=nextjs:nodejs /app/public          ./public

USER nextjs
EXPOSE 3000

# Lightweight liveness check: hit the standalone server's root, which
# 308-redirects to /support. Anything <500 = the runtime is up.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD wget -q --spider --tries=1 "http://127.0.0.1:${PORT}/" || exit 1

# `server.js` is emitted by `output: "standalone"`. PORT/HOSTNAME are read
# from env so a container orchestrator can override without rebuilds.
CMD ["node", "server.js"]
