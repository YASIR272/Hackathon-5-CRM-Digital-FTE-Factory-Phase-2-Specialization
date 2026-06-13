-- ============================================================
-- 003 gmail_checkpoints — up
-- ============================================================
-- Purpose: persist Gmail historyId per mailbox so that ingestion can
-- resume exactly where it left off after a pod restart or crash.
-- One row per monitored mailbox; updated after every successful
-- batch fetch (FR-001, FR-002).
-- ============================================================

CREATE TABLE IF NOT EXISTS gmail_checkpoints (
    mailbox     VARCHAR(255) NOT NULL PRIMARY KEY,
    history_id  BIGINT       NOT NULL,
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE  gmail_checkpoints IS
    'Last successfully-processed Gmail historyId per monitored mailbox.';
COMMENT ON COLUMN gmail_checkpoints.history_id IS
    'Monotonically increasing opaque id supplied by the Gmail API.';
