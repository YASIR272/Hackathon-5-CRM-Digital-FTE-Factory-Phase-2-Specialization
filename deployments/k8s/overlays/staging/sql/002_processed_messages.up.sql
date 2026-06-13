-- ============================================================
-- 002 processed_messages — up
-- ============================================================
-- Purpose: idempotency / dedup for Kafka consumers.
-- Keyed on message_id (UUID); replays produce no second side-effect.
-- Retention: 30 days (FR-009, Constitution §VII).
-- ============================================================

CREATE TABLE IF NOT EXISTS processed_messages (
    message_id     UUID        NOT NULL PRIMARY KEY,
    channel        VARCHAR(32) NOT NULL CHECK (channel IN ('email', 'whatsapp', 'webform')),
    correlation_id UUID        NOT NULL,
    first_seen_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_processed_messages_first_seen_at
    ON processed_messages (first_seen_at);

CREATE INDEX IF NOT EXISTS idx_processed_messages_correlation_id
    ON processed_messages (correlation_id);

COMMENT ON TABLE  processed_messages IS
    'Idempotency dedup for inbound events. Retained 30 days; reaper job sweeps older rows.';
COMMENT ON COLUMN processed_messages.message_id IS
    'Stable event id from the producing channel (Gmail Message-ID, Twilio MessageSid, webform UUID).';
