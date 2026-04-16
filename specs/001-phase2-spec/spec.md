# Phase 2: Specialization - Overall Specification

**Feature Branch**: `001-phase2-spec`  
**Created**: 2026-04-03  
**Status**: Draft  

---

## Phase 2 Overview

### Objective

Transform the Phase 1 keyword-based prototype into a production-grade, scalable, omnichannel Customer Success Digital FTE capable of handling real customer traffic across email, WhatsApp, and web form channels. The system must demonstrate production readiness through a 24-hour multi-channel chaos test with measurable performance, reliability, and quality metrics.

### Scope

**In Scope for Phase 2:**

- Production-grade multi-channel ingestion (Gmail API + PubSub, Twilio WhatsApp API, Next.js web form)
- Intelligent agent pipeline using OpenAI Agents SDK (Intent, Response, Escalation agents)
- PostgreSQL database as single source of truth for all customer data
- Kafka-based event-driven architecture for service communication
- Cross-channel customer memory with unified interaction history
- Knowledge base integration with citation requirements
- Escalation handling with proper team routing
- FastAPI backend with webhook endpoints
- Kubernetes deployment with auto-scaling and health checks
- Observability stack (Prometheus, Grafana, OpenTelemetry)
- Security implementation (JWT auth, PII encryption, webhook verification)
- 24-hour multi-channel chaos test preparation and execution

**Deferred to Phase 3:**

- Multi-language support (Phase 1 identified as high priority but requires NLP infrastructure)
- Contextual urgency analysis (intent-aware urgency scoring)
- Multi-intent response generation
- Semantic knowledge base search (TF-IDF/BM25)
- Customer health score dashboard with proactive outreach
- Response quality metrics and feedback loops
- Advanced analytics and reporting dashboards
- Mobile applications (iOS/Android)

### Success Criteria

**SC-001**: System processes messages from all 3 channels (email, WhatsApp, web form) with p95 latency < 2 seconds from message receipt to response sent

**SC-002**: System maintains 99.9% uptime during 24-hour test (max 43 seconds downtime allowed)

**SC-003**: Escalation rate stays within 15-40% range across all channels during 24-hour test

**SC-004**: Cross-channel memory continuity verified: customers contacting via multiple channels have unified history visible to agents with 100% accuracy

**SC-005**: Zero message loss during 24-hour test at 1000 messages/minute load

**SC-006**: All agent responses cite knowledge base sources when applicable (100% citation compliance)

**SC-007**: System auto-scales correctly: services scale up under load and scale down when idle without manual intervention

**SC-008**: Security audit passes: no hardcoded secrets, all webhooks verify signatures, PII encrypted at rest, SQL injection tests pass

**SC-009**: All services emit structured logs, Prometheus metrics, and distributed traces with correlation IDs (100% observability coverage)

**SC-010**: System handles 1000 messages/minute for 10 minutes with < 5% error rate and p95 latency < 3 seconds

---

## System Architecture

### Architecture Overview

The Phase 2 system follows an event-driven microservices architecture with Kafka as the central message bus. All inbound messages flow through Kafka topics, are processed by intelligent agents, and result in responses sent back through the originating channel. PostgreSQL serves as the single source of truth for all persistent data.

**Data Flow:**

1. **Ingestion Layer**: Channel-specific integrations (Gmail PubSub listener, Twilio webhook, Next.js API) receive messages and publish to Kafka `inbound.*` topics
2. **Event Bus**: Kafka distributes messages to consumers and maintains event log for replay/debugging
3. **Processing Layer**: Kafka consumer pulls messages, invokes agent pipeline, and publishes results to `tickets.*` and `responses.*` topics
4. **Agent Layer**: OpenAI Agents SDK agents (Intent, Response, Escalation) process messages using structured tools
5. **Data Layer**: PostgreSQL stores customers, tickets, interactions, and memory; agents query via tools
6. **Response Layer**: Channel-specific senders read from `responses.generated` topic and deliver via Gmail API, Twilio API, or web form callback
7. **Observability Layer**: All services emit logs/metrics/traces to Prometheus, Grafana, and OpenTelemetry collector

### Key Components

| Component | Technology | Purpose | Scaling |
|-----------|-----------|---------|---------|
| **API Service** | FastAPI | Web form endpoint, health checks, admin API | Horizontal (2-10 pods) |
| **Agents Service** | OpenAI Agents SDK | Intent classification, response generation, escalation decisions | Horizontal (2-8 pods) |
| **Kafka Consumer** | Python + Kafka client | Message processing orchestration, agent invocation | Horizontal (2-6 pods) |
| **Gmail Integration** | Gmail API + PubSub | Real-time email ingestion and sending | Horizontal (1-3 pods) |
| **WhatsApp Integration** | Twilio API | WhatsApp message ingestion and sending via webhook | Horizontal (1-3 pods) |
| **Web Service** | Next.js 14 | Customer-facing support form | Horizontal (2-10 pods) |
| **PostgreSQL** | PostgreSQL 15+ | Single source of truth for all data | Vertical (StatefulSet) |
| **Kafka** | Apache Kafka 3.5+ | Event streaming and service decoupling | Horizontal (3 brokers) |
| **Prometheus** | Prometheus | Metrics collection and alerting | Vertical (1 pod) |
| **Grafana** | Grafana | Metrics visualization and dashboards | Vertical (1 pod) |

---

## Key Features & Requirements

### Multi-Channel Ingestion

**FR-001**: System MUST ingest messages from Gmail via OAuth 2.0 authenticated API with PubSub push notifications for real-time delivery

**FR-002**: System MUST ingest messages from WhatsApp via Twilio API webhook with signature verification

**FR-003**: System MUST ingest messages from web form via FastAPI endpoint with CSRF protection and rate limiting (100 req/min per customer)

**FR-004**: All inbound messages MUST be published to appropriate Kafka topics (`inbound.email`, `inbound.whatsapp`, `inbound.webform`) with correlation IDs

**FR-005**: System MUST handle webhook delivery failures with exponential backoff retry (max 3 retries)

**FR-006**: All channel integrations MUST validate message format and reject malformed messages with appropriate error responses

### Intelligent Agent Pipeline

**FR-007**: Intent Agent MUST classify customer intent into one of 10 categories (password_reset, billing_inquiry, feature_request, bug_report, cancellation, complaint, praise, question, general_inquiry, empty_message)

**FR-008**: Intent Agent MUST extract entities (customer_id, product_name, dollar_amounts, dates) from message text

**FR-009**: Intent Agent MUST detect sentiment (positive, neutral, negative) with confidence score

**FR-010**: Response Agent MUST generate channel-appropriate responses following brand voice guidelines (formal for email, casual for WhatsApp, structured for web form)

**FR-011**: Response Agent MUST cite knowledge base article IDs when using KB content in responses

**FR-012**: Response Agent MUST NOT hallucinate information; if KB search returns no results, agent MUST escalate or state "I don't have information on this"

**FR-013**: Escalation Agent MUST evaluate 7 mandatory escalation rules (cancellation, critical urgency, negative + repeat, legal threat, safety concern, human request, billing dispute)

**FR-014**: Escalation Agent MUST evaluate confidence threshold (< 0.6 triggers escalation)

**FR-015**: Escalation Agent MUST evaluate customer health signals (2+ flags trigger escalation)

**FR-016**: All agent invocations MUST log token usage and estimated cost per interaction

**FR-017**: All agent tool calls MUST return structured JSON with defined schemas (no free-form text)

### Cross-Channel Customer Memory

**FR-018**: System MUST maintain single customer record in PostgreSQL with unified history across all channels

**FR-019**: Customer memory MUST include: interaction count, channels used (with counts), topics (accumulated set), sentiment trend (per-interaction scores), engagement level, communication style

**FR-020**: Agents MUST load customer history before generating responses

**FR-021**: Memory updates MUST be atomic (no partial writes)

**FR-022**: System MUST track sentiment trend with weighted averaging (recent interactions weighted higher)

**FR-023**: System MUST update engagement level based on sentiment trend (drops to "low" when average sentiment < -0.5)

### Escalation Handling

**FR-024**: System MUST create ticket before generating response (ticket-first principle)

**FR-025**: Tickets MUST use format `TICKET-YYYYMMDD-HHmmss-XXXX` with unique identifier

**FR-026**: Escalated tickets MUST route to appropriate team (retention, customer_success, management, general_support, billing)

**FR-027**: System MUST publish escalation events to `tickets.escalated` Kafka topic with reason and routing team

**FR-028**: Escalation rate MUST be tracked and alerted if outside 15-40% range

### Knowledge Base Integration

**FR-029**: System MUST search knowledge base using message-derived keywords (not intent labels)

**FR-030**: Knowledge base articles MUST have metadata: title, last_updated, author, version

**FR-031**: KB search MUST return top-3 ranked results with relevance scores

**FR-032**: Response Agent MUST include KB article citations in format `[KB-ARTICLE-ID]`

**FR-033**: System MUST handle KB search failures gracefully (escalate if no results found)

### Observability & Monitoring

**FR-034**: All services MUST emit structured JSON logs with: timestamp, level, service, correlation_id, message

**FR-035**: All services MUST expose Prometheus metrics: request count, latency (p50/p95/p99), error rate

**FR-036**: All services MUST participate in distributed tracing via OpenTelemetry with correlation IDs

**FR-037**: System MUST alert on: error rate > 5%, p95 latency > 2s, Kafka lag > 1000 messages

**FR-038**: All services MUST expose health check endpoints: `/health/live`, `/health/ready`, `/health/startup`

---

## Non-Functional Requirements

### Performance

- **NFR-001**: p95 response latency < 2 seconds (message receipt to response sent)
- **NFR-002**: p99 response latency < 5 seconds
- **NFR-003**: System throughput: 1000 messages/minute across all channels
- **NFR-004**: Database query latency: p95 < 100ms for customer history lookup
- **NFR-005**: Kafka consumer lag: < 1000 messages under normal load

### Scalability

- **NFR-006**: System MUST auto-scale based on CPU utilization (target: 70%)
- **NFR-007**: API service: 2-10 replicas
- **NFR-008**: Agents service: 2-8 replicas
- **NFR-009**: Kafka consumer: 2-6 replicas
- **NFR-010**: System MUST support 100k customers, 1M tickets, 10M interactions

### Reliability & Availability

- **NFR-011**: System uptime: 99.9% (43 minutes downtime/month allowed)
- **NFR-012**: Zero message loss during normal operations and failures
- **NFR-013**: All Kafka topics MUST have replication factor 3
- **NFR-014**: PostgreSQL MUST have automated backups every 6 hours with 30-day retention
- **NFR-015**: Services MUST implement graceful shutdown (drain connections, finish in-flight requests)

### Security & Compliance

- **NFR-016**: All API endpoints MUST require JWT authentication (except public webhooks with signature verification)
- **NFR-017**: Customer PII (names, emails, phone numbers) MUST be encrypted at rest using AES-256
- **NFR-018**: All database queries MUST use parameterized statements (no SQL injection)
- **NFR-019**: All webhooks MUST verify signatures before processing
- **NFR-020**: API endpoints MUST enforce rate limits (100 req/min per customer)
- **NFR-021**: All secrets MUST be injected via environment variables or Kubernetes Secrets (no hardcoded secrets)
- **NFR-022**: Customer data deletion requests MUST be processed within 30 days
- **NFR-023**: All PII access MUST be logged with timestamp, user, and purpose

### Observability

- **NFR-024**: All services MUST emit structured JSON logs
- **NFR-025**: All services MUST expose Prometheus metrics
- **NFR-026**: All services MUST participate in distributed tracing
- **NFR-027**: Correlation IDs MUST flow through all services and events
- **NFR-028**: Logs MUST be retained for 30 days
- **NFR-029**: Metrics MUST be retained for 90 days

---

## Deliverables for Phase 2 Completion

### Code Deliverables

1. **Services** (all with Dockerfile, tests, and K8s manifests):
   - FastAPI backend (`services/api/`)
   - OpenAI Agents SDK agents (`services/agents/`)
   - Kafka consumer (`services/kafka-consumer/`)
   - Gmail integration (`services/gmail-integration/`)
   - WhatsApp integration (`services/whatsapp-integration/`)

2. **Web Application**:
   - Next.js 14 support form (`web/`)

3. **Database**:
   - PostgreSQL schema (`database/schema.sql`)
   - Versioned migrations (`database/migrations/`)
   - Seed data for testing (`database/seed_data.sql`)

4. **Deployments**:
   - Kubernetes manifests for all services (`deployments/k8s/`)
   - Docker Compose for local development (`deployments/docker-compose.yml`)
   - Helm charts (optional) (`deployments/helm/`)

5. **Tests**:
   - Unit tests (80% coverage) in each service
   - Integration tests (`tests/integration/`)
   - E2E tests for all 3 channels (`tests/e2e/`)
   - Load tests (`tests/load/`)

### Documentation Deliverables

1. **Architecture Documentation** (`docs/architecture.md`):
   - System architecture diagram
   - Data flow diagrams
   - Service interaction patterns

2. **API Documentation** (`docs/api.md`):
   - OpenAPI/Swagger specs for all endpoints
   - Webhook payload formats
   - Authentication flows

3. **Deployment Guide** (`docs/deployment.md`):
   - Local development setup
   - Kubernetes deployment steps
   - Configuration management

4. **Operational Runbook** (`docs/runbook.md`):
   - Common operational tasks
   - Troubleshooting guides
   - Incident response procedures

### Test Execution Deliverables

1. **24-Hour Multi-Channel Test**:
   - Test plan document
   - Test execution results
   - Performance metrics report
   - Incident log (if any)

2. **Load Test Results**:
   - 1000 msg/min for 10 minutes
   - Latency distribution graphs
   - Error rate analysis
   - Auto-scaling behavior validation

3. **Security Audit Report**:
   - Secrets management verification
   - Webhook signature verification tests
   - PII encryption validation
   - SQL injection test results

4. **Observability Validation**:
   - Sample logs from all services
   - Grafana dashboard screenshots
   - Distributed trace examples
   - Alert configuration verification

---

## Dependencies & Assumptions

### Assumptions from Phase 1

- **A-001**: Phase 1 validated the 8-stage pipeline architecture (analyze, create ticket, get history, search KB, decide escalation, generate response, update memory, log interaction)
- **A-002**: Phase 1 identified 7 mandatory escalation rules that work correctly
- **A-003**: Phase 1 validated channel differentiation (email: formal, WhatsApp: casual <300 chars, web form: structured)
- **A-004**: Phase 1 validated confidence threshold of 0.6 for escalation decisions
- **A-005**: Phase 1 validated cross-channel memory continuity with JSON files (now migrating to PostgreSQL)
- **A-006**: Phase 1 test messages (`tests/test_messages.py`) provide baseline test coverage for Phase 2

### External Dependencies

- **D-001**: Twilio WhatsApp sandbox access for development and testing
- **D-002**: Gmail API OAuth 2.0 credentials and PubSub topic configuration
- **D-003**: OpenAI API access for Agents SDK (with sufficient quota for testing)
- **D-004**: Kubernetes cluster (local Minikube/Kind or cloud provider)
- **D-005**: Docker registry for container image storage
- **D-006**: SSL/TLS certificates for HTTPS endpoints
- **D-007**: Domain name for web form and webhook endpoints

### Technical Assumptions

- **A-007**: Kubernetes cluster has sufficient resources (16 CPU cores, 32GB RAM minimum)
- **A-008**: Network allows outbound HTTPS to Twilio, Gmail, OpenAI APIs
- **A-009**: PostgreSQL 15+ is available (managed service or self-hosted)
- **A-010**: Kafka 3.5+ is available (managed service or self-hosted)
- **A-011**: Development team has access to all required cloud services
- **A-012**: Phase 1 knowledge base articles are migrated to Phase 2 format

---

## Risks & Mitigations

### Risk 1: OpenAI API Rate Limits and Costs

**Impact**: High  
**Probability**: Medium  
**Description**: OpenAI Agents SDK may hit rate limits during load testing or incur unexpected costs during 24-hour test

**Mitigation**:
- Implement request queuing with exponential backoff for rate limit errors
- Set up cost monitoring alerts (alert if daily cost > $100)
- Use caching for repeated queries to reduce API calls
- Implement circuit breaker pattern to fail fast when API is unavailable
- Pre-purchase OpenAI credits and set hard spending limits

### Risk 2: Kafka Message Loss During Failures

**Impact**: Critical  
**Probability**: Low  
**Description**: Messages could be lost if Kafka brokers fail or consumers crash before processing

**Mitigation**:
- Configure Kafka topics with replication factor 3
- Enable Kafka producer acknowledgment (acks=all)
- Implement consumer offset management with manual commits after successful processing
- Set up Kafka monitoring with alerts for under-replicated partitions
- Test failure scenarios (broker restart, consumer crash) during integration testing

### Risk 3: Database Performance Bottleneck

**Impact**: High  
**Probability**: Medium  
**Description**: PostgreSQL may become bottleneck under high load (1000 msg/min = ~17 msg/sec)

**Mitigation**:
- Implement connection pooling (min 10, max 50 connections per service)
- Add indexes on all foreign keys and frequently queried columns
- Use read replicas for customer history lookups (if needed)
- Implement database query caching for KB articles
- Load test database separately before full system test
- Monitor slow query log and optimize queries > 100ms

### Risk 4: Cross-Channel Memory Race Conditions

**Impact**: Medium  
**Probability**: Medium  
**Description**: Concurrent updates to customer memory from multiple channels could cause data corruption or lost updates

**Mitigation**:
- Use PostgreSQL row-level locking (SELECT FOR UPDATE) for memory updates
- Implement optimistic locking with version numbers
- Make memory updates atomic (single transaction)
- Add integration tests for concurrent memory updates
- Monitor for deadlocks and lock timeouts

### Risk 5: 24-Hour Test Infrastructure Stability

**Impact**: High  
**Probability**: Medium  
**Description**: Infrastructure (K8s cluster, network, cloud services) may experience issues during 24-hour test

**Mitigation**:
- Run 24-hour test in dedicated environment (not shared with other workloads)
- Set up infrastructure monitoring (node health, disk space, network)
- Have rollback plan ready (previous stable version)
- Schedule test during low-traffic period with on-call support
- Run shorter duration tests (4-hour, 8-hour) before full 24-hour test
- Document all infrastructure dependencies and failure modes

---

This specification governs the scope and requirements for Phase 2: Specialization.
