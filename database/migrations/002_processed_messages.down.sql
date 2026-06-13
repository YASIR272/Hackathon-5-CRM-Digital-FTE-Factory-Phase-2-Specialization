-- ============================================================
-- 002 processed_messages — down
-- ============================================================

DROP INDEX IF EXISTS idx_processed_messages_correlation_id;
DROP INDEX IF EXISTS idx_processed_messages_first_seen_at;
DROP TABLE IF EXISTS processed_messages;
