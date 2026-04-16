# CRM Digital FTE - Phase 2: Specialization Constitution

**Version**: 2.0.0 | **Ratified**: 2026-04-02 | **Last Amended**: 2026-04-03

---

## Core Principles

### I. Production-First Architecture

Every component must be production-ready from day one. Phase 1 validated the concept with keyword matching and JSON files. Phase 2 delivers a scalable, observable, maintainable system capable of handling real customer traffic with proper monitoring, error handling, and recovery.

### II. Database as Source of Truth

PostgreSQL is the single source of truth for all customer data, tickets, interactions, and agent state. All customer interactions persist to the database before response generation. Schema migrations are versioned and reversible. No flat files, no in-memory-only state, no data loss on restart.

### III. Event-Driven Architecture

All cross-service communication flows through Kafka. Services communicate via events, not direct API calls (except synchronous user-facing endpoints). This provides reliable message delivery, replay capability for debugging, and decouples services for independent scaling.

### IV. Intelligent Agents with Structured Tools

Replace Phase 1 keyword-based classification with OpenAI Agents SDK. Agents use defined tool schemas for structured outputs. All agent responses are validated against schemas before persistence. Agents cite knowledge base sources and never hallucinate. Agent costs are tracked per interaction.

### V. API-First Integration

All external channels integrate via official APIs with proper authentication. Gmail uses OAuth 2.0 + PubSub for real-time delivery. WhatsApp uses Twilio API with webhook verification. Web forms use FastAPI endpoints with CSRF protection. No CLI simulation in production.

### VI. Cross-Channel Memory Continuity

Customer context persists across all channels. A customer who emails, then uses WhatsApp, then submits a web form has unified history visible to agents. Single customer record in PostgreSQL with channel-agnostic schema. Memory updates are atomic.

### VII. Observability by Default

Every service emits structured logs, metrics, and traces. No silent failures. Structured JSON logging includes timestamp, level, service, correlation_id, and message. Prometheus metrics track request count, latency (p50/p95/p99), and error rate. Distributed tracing via OpenTelemetry enables rapid diagnosis.

---

## Technology Stack

### Approved Technologies

| Layer | Technology | Version | Justification |
|-------|-----------|---------|---------------|
| Database | PostgreSQL | 15+ | ACID guarantees, JSON support, proven at scale |
| Event Streaming | Apache Kafka | 3.5+ | Reliable delivery, replay capability, decoupling |
| Backend API | FastAPI | 0.104+ | Async support, OpenAPI docs, type safety |
| Agent Framework | OpenAI Agents SDK | Latest | Structured tool use, multi-turn conversations |
| Email Integration | Gmail API + PubSub | v1 | Real-time push, OAuth 2.0 |
| WhatsApp Integration | Twilio API | Latest | Official WhatsApp Business API |
| Web Frontend | Next.js 14 + React 18 | Latest | SSR, API routes, TypeScript |
| Containers | Docker | 24+ | Standard containerization |
| Orchestration | Kubernetes | 1.28+ | Production-grade orchestration |
| Observability | Prometheus + Grafana | Latest | Metrics and dashboards |
| Tracing | OpenTelemetry | Latest | Distributed tracing standard |

### Prohibited Technologies

- Flat-file storage for production data (logs acceptable)
- Synchronous polling for message retrieval (use webhooks/PubSub)
- Hardcoded secrets in code or Dockerfiles
- Keyword-based classification (Phase 1 only)
- Single-threaded blocking operations in API endpoints

---

## Folder Structure

```
Phase-2-Specialization/
├── specs/                          # Feature specifications and constitution
│   ├── sp.constitution.md
│   └── <feature-name>/
│       ├── spec.md
│       ├── plan.md
│       └── tasks.md
│
├── services/                       # Microservices (isolated)
│   ├── api/                        # FastAPI backend
│   ├── agents/                     # OpenAI Agents SDK agents
│   ├── kafka-consumer/             # Kafka message processor
│   ├── gmail-integration/          # Gmail API + PubSub
│   └── whatsapp-integration/       # Twilio WhatsApp webhook
│
├── web/                            # Next.js web support form
│   ├── src/app/
│   ├── components/
│   └── Dockerfile
│
├── database/                       # PostgreSQL schema and migrations
│   ├── migrations/
│   ├── schema.sql
│   └── seed_data.sql
│
├── deployments/                    # Kubernetes manifests
│   ├── k8s/
│   ├── docker-compose.yml
│   └── helm/
│
├── tests/                          # Integration and E2E tests
│   ├── integration/
│   ├── e2e/
│   └── load/
│
├── docs/                           # Documentation
│   ├── architecture.md
│   ├── api.md
│   └── runbook.md
│
└── history/                        # SDD artifacts
    ├── prompts/
    └── adr/
```

**Key Principles:**
- **Service Isolation**: Each service has its own src/, tests/, Dockerfile, and dependencies
- **Database Centralization**: All schema definitions in database/, not scattered across services
- **Deployment Separation**: All K8s manifests in deployments/, not mixed with application code
- **Test Organization**: Unit tests with code, integration tests in top-level tests/

---

## Security, Privacy & Compliance

### Authentication & Authorization
- All API endpoints require JWT tokens (except public webhooks with signature verification)
- Internal services authenticate via mutual TLS or service accounts
- Customer IDs validated against PostgreSQL before data access
- Agents cannot access customer data outside assigned tickets

### Data Privacy
- Customer names, emails, phone numbers encrypted at rest in PostgreSQL
- Customer interactions retained for 90 days, then archived or deleted
- System supports customer data deletion requests within 30 days
- All PII access logged with timestamp, user, and purpose

### Secrets Management
- API keys, database passwords, OAuth tokens injected via environment variables or Kubernetes Secrets
- All secrets support rotation without service restart
- Services have minimal permissions (read-only database users where applicable)

### Input Validation
- All webhooks (Twilio, Gmail PubSub) verify signatures before processing
- All database queries use parameterized statements (no SQL injection)
- Web form inputs sanitized before rendering (no XSS)
- API endpoints enforce rate limits (100 req/min per customer)

---

## Agent Architecture

### Agent Responsibilities

| Agent | Purpose | Key Tools | Output |
|-------|---------|-----------|--------|
| **Intent Agent** | Classify intent, extract entities, detect sentiment | `classify_intent`, `extract_entities`, `detect_sentiment` | Structured intent + entities + sentiment |
| **Response Agent** | Generate channel-appropriate responses | `search_kb`, `format_response`, `cite_sources` | Response text + KB citations |
| **Escalation Agent** | Decide if human escalation needed | `check_escalation_rules`, `calculate_confidence`, `assess_health` | Escalate (yes/no) + routing team |

### Tool Design Principles

1. **Structured Outputs**: Every tool returns JSON with defined schema (no free-form text)
2. **Idempotency**: Tools are safe to retry (e.g., ticket creation checks for duplicates)
3. **Error Handling**: Tools return error objects, not exceptions that crash agents
4. **Observability**: Every tool call logs: tool name, input params, output, duration, success/failure

### Agent Constraints

- Agents call tools; tools access database (no direct database access)
- Agents use tools that wrap external APIs (no direct API calls)
- Agent prompts + context stay under 100k tokens
- Every agent invocation logs token usage and estimated cost

### Knowledge Base Grounding

- Response Agent must cite KB article IDs in responses
- If KB search returns no results, agent escalates or says "I don't have information on this"
- All KB articles have metadata: title, last_updated, author, version

---

## Database & Event-Driven Design

### PostgreSQL Schema Principles

- **Normalization**: No duplicate customer records across channels
- **Audit Trails**: All tables have `created_at` and `updated_at` timestamps
- **Soft Deletes**: Customer and ticket deletions use `deleted_at` column
- **Indexes**: All foreign keys and frequently queried columns indexed

### Core Tables

```sql
customers (
  id UUID PRIMARY KEY,
  email TEXT UNIQUE,
  phone TEXT UNIQUE,
  name_encrypted BYTEA,
  vip_status BOOLEAN DEFAULT FALSE,
  created_at TIMESTAMP,
  updated_at TIMESTAMP,
  deleted_at TIMESTAMP
)

tickets (
  id UUID PRIMARY KEY,
  ticket_number TEXT UNIQUE,
  customer_id UUID REFERENCES customers(id),
  channel TEXT,
  status TEXT,
  assigned_team TEXT,
  created_at TIMESTAMP,
  resolved_at TIMESTAMP
)

interactions (
  id UUID PRIMARY KEY,
  ticket_id UUID REFERENCES tickets(id),
  customer_id UUID REFERENCES customers(id),
  channel TEXT,
  direction TEXT,
  message_text TEXT,
  intent TEXT,
  sentiment FLOAT,
  confidence FLOAT,
  agent_cost_usd DECIMAL(10,4),
  created_at TIMESTAMP
)

customer_memory (
  customer_id UUID PRIMARY KEY REFERENCES customers(id),
  interaction_count INT,
  channels_used JSONB,
  topics JSONB,
  sentiment_trend JSONB,
  engagement_level TEXT,
  communication_style TEXT,
  updated_at TIMESTAMP
)
```

### Kafka Topics

| Topic | Purpose | Retention |
|-------|---------|-----------|
| `inbound.email` | Gmail messages | 7 days |
| `inbound.whatsapp` | Twilio WhatsApp messages | 7 days |
| `inbound.webform` | Web form submissions | 7 days |
| `tickets.created` | New ticket events | 30 days |
| `tickets.escalated` | Escalation events | 30 days |
| `responses.generated` | Agent responses | 7 days |
| `memory.updated` | Customer memory changes | 7 days |

### Event Schema Rules

- All events include `correlation_id` for tracing
- All events include ISO 8601 timestamps
- Event schemas include `schema_version` field
- Schema changes are backward compatible for 90 days

---

## Deployment & Scalability

### Kubernetes Requirements

Every service must have:
1. **Deployment Manifest**: Replicas, resource limits, health checks
2. **Service Manifest**: ClusterIP or LoadBalancer for external access
3. **ConfigMap**: Non-secret configuration (Kafka brokers, database host)
4. **Secret**: Sensitive configuration (database password, API keys)
5. **HorizontalPodAutoscaler**: CPU-based scaling (target: 70% CPU utilization)

### Resource Limits

| Service | CPU Request | CPU Limit | Memory Request | Memory Limit | Replicas (min/max) |
|---------|-------------|-----------|----------------|--------------|-------------------|
| API | 500m | 2000m | 512Mi | 2Gi | 2 / 10 |
| Agents | 1000m | 4000m | 1Gi | 4Gi | 2 / 8 |
| Kafka Consumer | 500m | 2000m | 512Mi | 2Gi | 2 / 6 |
| Gmail Integration | 250m | 1000m | 256Mi | 1Gi | 1 / 3 |
| WhatsApp Integration | 250m | 1000m | 256Mi | 1Gi | 1 / 3 |
| PostgreSQL | 2000m | 4000m | 4Gi | 8Gi | 1 (StatefulSet) |
| Kafka | 1000m | 2000m | 2Gi | 4Gi | 3 (StatefulSet) |

### Health Checks

- **Liveness Probe** (`/health/live`): Returns 200 if service is running
- **Readiness Probe** (`/health/ready`): Returns 200 if service can handle traffic (database connected, Kafka reachable)
- **Startup Probe** (`/health/startup`): Returns 200 when initialization complete

### Scalability Targets

- **Throughput**: 1000 messages/minute across all channels
- **Latency**: p95 response time < 2 seconds (message receipt to response sent)
- **Availability**: 99.9% uptime (43 minutes downtime/month allowed)
- **Data Volume**: Support 100k customers, 1M tickets, 10M interactions

---

## Testing & Acceptance Criteria

### Test Pyramid

| Test Type | Coverage Target | Location | Run Frequency |
|-----------|----------------|----------|---------------|
| Unit Tests | 80% code coverage | `services/*/tests/` | Every commit |
| Integration Tests | All service boundaries | `tests/integration/` | Every PR |
| Contract Tests | All API endpoints | `services/api/tests/contract/` | Every PR |
| E2E Tests | Critical user journeys | `tests/e2e/` | Nightly |
| Load Tests | Scalability targets | `tests/load/` | Weekly |

### Test Requirements

- Every function with business logic has unit tests
- Every Kafka topic producer/consumer pair has integration tests
- Every API endpoint has OpenAPI schema validation
- All 3 channels (email, WhatsApp, web form) have end-to-end tests
- System handles 1000 msg/min for 10 minutes without errors

### Test Data

- Test suite uses synthetic customer data (no real PII)
- Tests clean up after themselves (delete test tickets/customers)
- Tests never run against production database or Kafka

### Phase 2 Completion Criteria

Before declaring Phase 2 complete, the system must pass:

**1. 24-Hour Multi-Channel Test**
- Process real messages from all 3 channels for 24 hours
- Zero crashes
- < 5% error rate
- p95 latency < 2s
- Escalation rate 15-40%
- Cross-channel memory continuity verified

**2. Load Test**
- Handle 1000 messages/minute for 10 minutes
- Zero message loss
- p95 latency < 3s
- All services auto-scale correctly

**3. Security Audit**
- No hardcoded secrets
- All webhooks verify signatures
- PII encrypted at rest
- SQL injection tests pass

**4. Observability Validation**
- All services emit structured JSON logs
- Prometheus metrics (request count, latency, errors)
- Distributed traces with correlation IDs

---

## Amendment Process

### When to Amend

This constitution must be amended when:
- Technology stack changes (adding/removing approved technologies)
- Architecture changes (modifying service boundaries or data flow)
- Security policy changes (new compliance requirements)
- Principle violations (justified exceptions that should become new rules)

### Amendment Procedure

1. **Propose**: Create ADR documenting the change and rationale
2. **Review**: Team reviews ADR (minimum 2 approvals required)
3. **Update**: Amend constitution with version bump (MAJOR for breaking changes, MINOR for additions)
4. **Propagate**: Update all dependent templates and documentation
5. **Announce**: Notify team of changes and effective date

### Version History

- **Version 2.0.0** (2026-04-02): Initial Phase 2 constitution - production-grade architecture
- **Version 1.0.0** (2026-03-27): Phase 1 constitution (prototype/incubation) - SUPERSEDED

---

This constitution governs all work during Phase 2: Specialization.
