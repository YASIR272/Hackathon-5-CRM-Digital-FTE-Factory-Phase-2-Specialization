-- ============================================================
-- CRM Digital FTE Factory - Database Schema
-- ============================================================
-- Baseline schema from Phase 2 (customers, tickets, interactions,
-- customer_memory). Phase 3 additions (processed_messages,
-- gmail_checkpoints, secret_rotation_log, pii_access_log,
-- customer_identity_resolution) are applied via forward-only
-- migrations under ./migrations/ and are NOT duplicated here.
--
-- Run order:
--   1. Apply this file once to initialise a fresh database.
--   2. Apply migrations in ./migrations/ in ascending numeric order
--      (alembic or plain psql). Every up.sql has a matching
--      down.sql tested in CI.
-- ============================================================

CREATE TABLE customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    phone VARCHAR(50),
    company VARCHAR(255),
    status VARCHAR(50) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'churned')),
    vip_status BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_customers_email ON customers (email);
CREATE INDEX idx_customers_status ON customers (status);

CREATE TABLE tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_number VARCHAR(50) NOT NULL UNIQUE,
    customer_id UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    channel VARCHAR(50) NOT NULL CHECK (channel IN ('email', 'whatsapp', 'webform')),
    status VARCHAR(50) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved', 'escalated', 'closed')),
    assigned_team VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_tickets_customer_id ON tickets (customer_id);
CREATE INDEX idx_tickets_status ON tickets (status);

CREATE TABLE interactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    customer_id UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    channel VARCHAR(50) NOT NULL CHECK (channel IN ('email', 'whatsapp', 'webform')),
    direction VARCHAR(20) NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    message_text TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_interactions_ticket_id ON interactions (ticket_id);
CREATE INDEX idx_interactions_customer_id ON interactions (customer_id);

CREATE TABLE customer_memory (
    customer_id UUID PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
    interaction_count INT DEFAULT 0,
    channels_used JSONB DEFAULT '[]'::jsonb,
    main_topics JSONB DEFAULT '[]'::jsonb,
    sentiment_trend JSONB DEFAULT '[]'::jsonb,
    engagement_level VARCHAR(20) DEFAULT 'neutral',
    communication_style VARCHAR(20) DEFAULT 'neutral',
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL
);

CREATE INDEX idx_tickets_channel_status ON tickets(channel, status) WHERE deleted_at IS NULL;
CREATE INDEX idx_interactions_channel ON interactions(channel) WHERE deleted_at IS NULL;
CREATE INDEX idx_customer_memory_customer_id ON customer_memory(customer_id);
