-- ============================================================
-- 005 pii_access_log — up
-- ============================================================
-- Purpose: append-only audit of every PII read
-- (Constitution §V — PII & Data Protection).
-- ============================================================

CREATE TABLE IF NOT EXISTS pii_access_log (
    id             BIGSERIAL   PRIMARY KEY,
    accessed_at    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actor          VARCHAR(255) NOT NULL,
    customer_id    UUID         NOT NULL,
    purpose        VARCHAR(255) NOT NULL,
    correlation_id UUID         NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pii_access_log_customer_id
    ON pii_access_log (customer_id);
CREATE INDEX IF NOT EXISTS idx_pii_access_log_accessed_at
    ON pii_access_log (accessed_at);
CREATE INDEX IF NOT EXISTS idx_pii_access_log_correlation_id
    ON pii_access_log (correlation_id);

-- Append-only: reject UPDATE and DELETE at the DB level.
CREATE OR REPLACE FUNCTION reject_mutation_pii_access_log() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'pii_access_log is append-only; % not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_pii_access_log_no_update ON pii_access_log;
CREATE TRIGGER trg_pii_access_log_no_update
    BEFORE UPDATE OR DELETE ON pii_access_log
    FOR EACH ROW EXECUTE FUNCTION reject_mutation_pii_access_log();

COMMENT ON TABLE pii_access_log IS
    'Append-only audit of every PII read. Written by the shared PII access helper.';
