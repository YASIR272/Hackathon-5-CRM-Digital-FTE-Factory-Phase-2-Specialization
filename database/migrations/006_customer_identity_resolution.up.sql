-- ============================================================
-- 006 customer_identity_resolution — up
-- ============================================================
-- Purpose: store the deterministic identity-resolution rules in-use
-- and an audit trail of every resolution decision (FR-012, Edge
-- Cases: shared-household phone, typo-matched email).
-- ============================================================

-- Rule set in effect. One row per named rule, weighted for tie-breaking.
CREATE TABLE IF NOT EXISTS customer_identity_rules (
    rule_name   VARCHAR(64)  NOT NULL PRIMARY KEY,
    description TEXT         NOT NULL,
    weight      INTEGER      NOT NULL,
    enabled     BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Audit trail of every decision made by the resolver (merge vs.
-- split-and-flag). Append-only.
CREATE TABLE IF NOT EXISTS customer_identity_decisions (
    id              BIGSERIAL   PRIMARY KEY,
    decided_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    correlation_id  UUID         NOT NULL,
    candidate_email BYTEA,
    candidate_phone BYTEA,
    matched_customer_id UUID,
    decision        VARCHAR(32) NOT NULL CHECK (decision IN ('match', 'new', 'split_and_flag')),
    rule_fired      VARCHAR(64),
    notes           TEXT
);

CREATE INDEX IF NOT EXISTS idx_cid_decisions_decided_at
    ON customer_identity_decisions (decided_at);
CREATE INDEX IF NOT EXISTS idx_cid_decisions_correlation_id
    ON customer_identity_decisions (correlation_id);
CREATE INDEX IF NOT EXISTS idx_cid_decisions_matched_customer_id
    ON customer_identity_decisions (matched_customer_id);

-- Append-only: reject UPDATE and DELETE at the DB level.
CREATE OR REPLACE FUNCTION reject_mutation_cid_decisions() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'customer_identity_decisions is append-only; % not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_cid_decisions_no_update ON customer_identity_decisions;
CREATE TRIGGER trg_cid_decisions_no_update
    BEFORE UPDATE OR DELETE ON customer_identity_decisions
    FOR EACH ROW EXECUTE FUNCTION reject_mutation_cid_decisions();

COMMENT ON TABLE customer_identity_rules IS
    'Deterministic rules used by the shared identity resolver. Highest weight wins.';
COMMENT ON TABLE customer_identity_decisions IS
    'Append-only audit of every identity resolution decision. PII fields are encrypted BYTEA.';
