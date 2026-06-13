-- ============================================================
-- 007 customers_pii_encryption — down
-- ============================================================
-- Reverses the schema changes from 007.up.sql. Does NOT re-create
-- the plaintext UNIQUE(email) constraint because decrypting to
-- restore plaintext is out of scope for a rollback — a forward-fix
-- migration is the intended recovery path.
-- ============================================================

DROP INDEX IF EXISTS uq_customers_email_fingerprint;

ALTER TABLE customers
    DROP COLUMN IF EXISTS email_fingerprint,
    DROP COLUMN IF EXISTS name_enc,
    DROP COLUMN IF EXISTS phone_enc,
    DROP COLUMN IF EXISTS email_enc;

-- Restore Phase 2 constraints. Safe only if plaintext email/name
-- are still populated (i.e. the backfill has not yet run).
ALTER TABLE customers ALTER COLUMN email SET NOT NULL;
ALTER TABLE customers ALTER COLUMN name  SET NOT NULL;
ALTER TABLE customers ADD CONSTRAINT customers_email_key UNIQUE (email);
