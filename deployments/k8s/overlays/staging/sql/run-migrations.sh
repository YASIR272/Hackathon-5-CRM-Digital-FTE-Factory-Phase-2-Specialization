#!/bin/sh
# Idempotent DB bootstrap for crm-staging. Mounted into the migrate Job via a
# configMapGenerator alongside schema.sql and the numbered migrations.
#
# Order is load-bearing: schema.sql creates the baseline tables (customers,
# tickets, interactions, customer_memory); migrations 002..007 then extend them.
# 007 ALTERs `customers`, so schema.sql MUST run first.
#
# Idempotency: forward-only migrations are not guarded individually, so we gate
# the whole run on whether the baseline already exists. If `customers` is present
# we assume the DB is initialised and exit 0 — re-applying the overlay is a no-op.
set -eu

: "${DATABASE_URL:?DATABASE_URL must be set (from api-secrets)}"

echo "=== checking whether crm-staging DB is already initialised ==="
EXISTS="$(psql "${DATABASE_URL}" -tAc \
  "SELECT to_regclass('public.customers') IS NOT NULL;" 2>/dev/null || echo error)"

if [ "$EXISTS" = "t" ]; then
  echo "    customers table already present — DB initialised, nothing to do."
  exit 0
fi
if [ "$EXISTS" = "error" ]; then
  echo "!!! could not reach the database with DATABASE_URL — failing so the Job retries." >&2
  exit 1
fi

echo "=== [1/2] applying baseline schema.sql ==="
psql "${DATABASE_URL}" -v ON_ERROR_STOP=1 -f /sql/schema.sql

echo "=== [2/2] applying forward migrations 002..007 (ascending) ==="
for f in $(ls /sql/0*.up.sql | sort); do
  echo "    applying $(basename "$f")"
  psql "${DATABASE_URL}" -v ON_ERROR_STOP=1 -f "$f"
done

echo "=== verifying ==="
psql "${DATABASE_URL}" -tAc \
  "SELECT 'tables=' || count(*) FROM pg_tables WHERE schemaname='public';"
psql "${DATABASE_URL}" -tAc \
  "SELECT 'pgcrypto=' || (SELECT count(*) FROM pg_extension WHERE extname='pgcrypto');"

echo "=== migration bootstrap complete ==="
