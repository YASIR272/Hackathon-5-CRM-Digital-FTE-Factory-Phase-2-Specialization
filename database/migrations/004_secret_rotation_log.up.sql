-- ============================================================
-- 004 secret_rotation_log — up
-- ============================================================
-- Purpose: append-only audit of every secret rotation event
-- (Constitution §V; plan M1 deliverable).
-- ============================================================

CREATE TABLE IF NOT EXISTS secret_rotation_log (
    id             BIGSERIAL   PRIMARY KEY,
    secret_name    VARCHAR(255) NOT NULL,
    rotated_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rotated_by     VARCHAR(255) NOT NULL,
    version_before VARCHAR(64),
    version_after  VARCHAR(64)  NOT NULL,
    notes          TEXT
);

CREATE INDEX IF NOT EXISTS idx_secret_rotation_log_secret_name
    ON secret_rotation_log (secret_name);
CREATE INDEX IF NOT EXISTS idx_secret_rotation_log_rotated_at
    ON secret_rotation_log (rotated_at);

-- Append-only: reject UPDATE and DELETE at the DB level.
CREATE OR REPLACE FUNCTION reject_mutation_secret_rotation_log() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'secret_rotation_log is append-only; % not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_secret_rotation_log_no_update ON secret_rotation_log;
CREATE TRIGGER trg_secret_rotation_log_no_update
    BEFORE UPDATE OR DELETE ON secret_rotation_log
    FOR EACH ROW EXECUTE FUNCTION reject_mutation_secret_rotation_log();

COMMENT ON TABLE secret_rotation_log IS
    'Append-only audit of every secret rotation event. Fed by the rotation script / SIGHUP reload path.';
