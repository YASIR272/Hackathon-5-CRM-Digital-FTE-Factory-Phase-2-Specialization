-- ============================================================
-- 006 customer_identity_resolution — down
-- ============================================================

DROP TRIGGER IF EXISTS trg_cid_decisions_no_update ON customer_identity_decisions;
DROP FUNCTION IF EXISTS reject_mutation_cid_decisions();
DROP INDEX IF EXISTS idx_cid_decisions_matched_customer_id;
DROP INDEX IF EXISTS idx_cid_decisions_correlation_id;
DROP INDEX IF EXISTS idx_cid_decisions_decided_at;
DROP TABLE IF EXISTS customer_identity_decisions;
DROP TABLE IF EXISTS customer_identity_rules;
