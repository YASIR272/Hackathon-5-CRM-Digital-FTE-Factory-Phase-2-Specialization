-- ============================================================
-- 005 pii_access_log — down
-- ============================================================

DROP TRIGGER IF EXISTS trg_pii_access_log_no_update ON pii_access_log;
DROP FUNCTION IF EXISTS reject_mutation_pii_access_log();
DROP INDEX IF EXISTS idx_pii_access_log_correlation_id;
DROP INDEX IF EXISTS idx_pii_access_log_accessed_at;
DROP INDEX IF EXISTS idx_pii_access_log_customer_id;
DROP TABLE IF EXISTS pii_access_log;
