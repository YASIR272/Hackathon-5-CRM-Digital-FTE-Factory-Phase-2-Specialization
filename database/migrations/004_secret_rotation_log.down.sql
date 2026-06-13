-- ============================================================
-- 004 secret_rotation_log — down
-- ============================================================

DROP TRIGGER IF EXISTS trg_secret_rotation_log_no_update ON secret_rotation_log;
DROP FUNCTION IF EXISTS reject_mutation_secret_rotation_log();
DROP INDEX IF EXISTS idx_secret_rotation_log_rotated_at;
DROP INDEX IF EXISTS idx_secret_rotation_log_secret_name;
DROP TABLE IF EXISTS secret_rotation_log;
