-- ============================================================
-- 007 customers_pii_encryption — up
-- ============================================================
-- Purpose: prepare customers.{email, phone, name} for PII-at-rest
-- encryption (Constitution §V; FR-019). Adds BYTEA ciphertext
-- columns and a deterministic email fingerprint used for lookups
-- and UNIQUE enforcement (pgcrypto encryption is non-deterministic).
--
-- The actual ciphertext is written by the backfill job in
-- services/api/jobs/pii_backfill.py (T011). This migration only
-- prepares the schema; no plaintext is touched until the job runs.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

ALTER TABLE customers
    ADD COLUMN IF NOT EXISTS email_enc      BYTEA,
    ADD COLUMN IF NOT EXISTS phone_enc      BYTEA,
    ADD COLUMN IF NOT EXISTS name_enc       BYTEA,
    -- HMAC-SHA256(email) as a deterministic lookup key.
    -- Replaces the plaintext UNIQUE(email) contract; same 32 bytes for
    -- the same email every time so we can still dedup and index.
    ADD COLUMN IF NOT EXISTS email_fingerprint BYTEA;

-- The backfill job zeroes the plaintext columns; relax the
-- Phase 2 constraints that would otherwise block that UPDATE.
-- UNIQUE/NOT NULL enforcement migrates onto email_fingerprint.
ALTER TABLE customers ALTER COLUMN email DROP NOT NULL;
ALTER TABLE customers ALTER COLUMN name  DROP NOT NULL;
ALTER TABLE customers DROP CONSTRAINT IF EXISTS customers_email_key;

CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_email_fingerprint
    ON customers (email_fingerprint)
    WHERE email_fingerprint IS NOT NULL;

COMMENT ON COLUMN customers.email_enc IS
    'pgp_sym_encrypt(email, PII_MASTER_KEY). Random IV per call; do NOT use for lookups.';
COMMENT ON COLUMN customers.phone_enc IS
    'pgp_sym_encrypt(phone, PII_MASTER_KEY). NULL if plaintext phone was NULL.';
COMMENT ON COLUMN customers.name_enc IS
    'pgp_sym_encrypt(name, PII_MASTER_KEY).';
COMMENT ON COLUMN customers.email_fingerprint IS
    'hmac(email, PII_FP_KEY, ''sha256''). Deterministic lookup/dedup key replacing UNIQUE(email).';
