# Implementation Plan: Phase 2 Specialization

**Branch**: `001-phase2-spec` | **Date**: 2026-04-03 | **Spec**: [spec.md](spec.md)  
**Input**: Feature specification from `/specs/001-phase2-spec/spec.md`

---

## Summary

Phase 2 transforms the Phase 1 keyword-based prototype into a production-grade, event-driven microservices system. The implementation follows a phased approach: Foundation (database + Kafka), Core Infrastructure (API + agents), Channel Integrations (Gmail, WhatsApp, web form), Observability, and Testing. The system uses PostgreSQL as single source of truth, Kafka for event streaming, OpenAI Agents SDK for intelligent processing, and Kubernetes for orchestration. Final deliverable is a 24-hour multi-channel chaos test demonstrating production readiness.

---

## Technical Context

**Language/Version**: Python 3.11+ (services), TypeScript/JavaScript (Next.js web)  
**Primary Dependencies**: FastAPI 0.104+, OpenAI Agents SDK, Kafka Python client, psycopg3, Next.js 14, React 18  
**Storage**: PostgreSQL 15+ (primary), Kafka 3.5+ (event streaming)  
**Testing**: pytest (Python services), Jest/React Testing Library (Next.js), Locust (load testing)  
**Target Platform**: Kubernetes 1.28+ (production), Docker Compose (local development)  
**Project Type**: Microservices (5 Python services + 1 Next.js web app)  
**Performance Goals**: 1000 msg/min throughput, p95 latency < 2s, p99 < 5s  
**Constraints**: 99.9% uptime, zero message loss, 15-40% escalation rate, 100% citation compliance  
**Scale/Scope**: 100k customers, 1M tickets, 10M interactions, 10 services, 7 Kafka topics

---

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

### Production-First Architecture ✅
- All components designed for production from day one
- No prototypes or "fix it later" technical debt
- Proper monitoring, error handling, and recovery mechanisms

### Database as Source of Truth ✅
- PostgreSQL is single source of truth
- All interactions persist before response generation
- Versioned, reversible schema migrations
- No flat files for production data

### Event-Driven Architecture ✅
- Kafka for all cross-service communication
- Services communicate via events (except synchronous user endpoints)
- Reliable message delivery with replay capability

### Intelligent Agents with Structured Tools ✅
- OpenAI Agents SDK replaces Phase 1 keyword matching
- Agents use defined tool schemas for structured outputs
- Agent responses validated against schemas
- KB citation requirements enforced

### API-First Integration ✅
- Gmail: OAuth 2.0 + PubSub (no polling)
- WhatsApp: Twilio API with webhook verification
- Web form: FastAPI with CSRF protection
- No CLI simulation in production

### Cross-Channel Memory Continuity ✅
- Single customer record in PostgreSQL
- Unified history across all channels
- Atomic memory updates

### Observability by Default ✅
- Structured JSON logs from all services
- Prometheus metrics (request count, latency, error rate)
- Distributed tracing via OpenTelemetry
- Correlation IDs flow through all services

**Gate Status**: ✅ PASSED - All constitution principles satisfied

---

## Project Structure

### Documentation (this feature)

```text
specs/001-phase2-spec/
├── plan.md              # This file
├── spec.md              # Feature specification (approved)
├── research.md          # Phase 0 output (technology decisions)
├── data-model.md        # Phase 1 output (database schema)
├── quickstart.md        # Phase 1 output (local dev setup)
├── contracts/           # Phase 1 output (API contracts)
│   ├── api-openapi.yaml
│   ├── kafka-events.yaml
│   └── agent-tools.yaml
└── tasks.md             # Phase 2 output (/sp.tasks command)
```

### Source Code (repository root)

```text
Phase-2-Specialization/
├── services/                       # Microservices
│   ├── api/                        # FastAPI backend
│   │   ├── src/
│   │   │   ├── main.py
│   │   │   ├── routers/
│   │   │   ├── models/
│   │   │   ├── db/
│   │   │   └── config.py
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   │
│   ├── agents/                     # OpenAI Agents SDK
│   │   ├── src/
│   │   │   ├── intent_agent.py
│   │   │   ├── response_agent.py
│   │   │   ├── escalation_agent.py
│   │   │   └── tools/
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   │
│   ├── kafka-consumer/             # Message processor
│   │   ├── src/
│   │   │   ├── consumer.py
│   │   │   ├── handlers/
│   │   │   └── config.py
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   │
│   ├── gmail-integration/          # Gmail API + PubSub
│   │   ├── src/
│   │   │   ├── pubsub_listener.py
│   │   │   ├── gmail_client.py
│   │   │   └── config.py
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   │
│   └── whatsapp-integration/       # Twilio webhook
│       ├── src/
│       │   ├── webhook.py
│       │   ├── twilio_client.py
│       │   └── config.py
│       ├── tests/
│       ├── Dockerfile
│       └── requirements.txt
│
├── web/                            # Next.js support form
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   └── lib/
│   ├── tests/
│   ├── Dockerfile
│   └── package.json
│
├── database/                       # PostgreSQL
│   ├── migrations/
│   ├── schema.sql
│   └── seed_data.sql
│
├── deployments/                    # Kubernetes
│   ├── k8s/
│   ├── docker-compose.yml
│   └── helm/
│
└── tests/                          # Integration/E2E
    ├── integration/
    ├── e2e/
    └── load/
```

**Structure Decision**: Microservices architecture with isolated services. Each service has independent src/, tests/, Dockerfile, and dependencies per constitution folder structure rules. Database and deployment configurations centralized. Integration and E2E tests in top-level tests/ directory.

---

## Phased Implementation Approach

### Phase 1: Foundation (Database + Kafka)

**Goal**: Establish data persistence and event streaming infrastructure

**Key Deliverables**:
- PostgreSQL schema with 4 core tables (customers, tickets, interactions, customer_memory)
- Database migrations framework (Alembic)
- Kafka cluster setup (3 brokers, 7 topics with replication factor 3)
- Docker Compose for local development
- Connection pooling and basic observability

**Dependencies**: None (starting point)

**Success Criteria**:
- PostgreSQL accepts connections with connection pooling (10-50 connections)
- All 4 tables created with proper indexes and foreign keys
- Kafka topics created with correct retention policies
- Docker Compose brings up PostgreSQL + Kafka successfully
- Basic health checks pass for database and Kafka

**Estimated Effort**: Medium (1-2 weeks)

---

### Phase 2: Core API & Infrastructure

**Goal**: Build FastAPI backend and basic agent framework

**Key Deliverables**:
- FastAPI service with health endpoints (`/health/live`, `/health/ready`, `/health/startup`)
- Database connection layer with connection pooling
- Basic agent tool framework (database query tools, KB search tools)
- JWT authentication middleware
- CSRF protection for web endpoints
- Structured logging (JSON format with correlation IDs)
- Prometheus metrics endpoints

**Dependencies**: Phase 1 (database and Kafka must be running)

**Success Criteria**:
- FastAPI service starts and responds to health checks
- Database queries execute with p95 < 100ms
- JWT authentication works correctly
- Structured logs emitted in JSON format
- Prometheus metrics endpoint returns valid metrics

**Estimated Effort**: High (2-3 weeks)

---

### Phase 3: Agent Pipeline Implementation

**Goal**: Implement OpenAI Agents SDK agents with structured tools

**Key Deliverables**:
- Intent Agent (classify intent, extract entities, detect sentiment)
- Response Agent (generate responses, search KB, cite sources)
- Escalation Agent (evaluate rules, calculate confidence, assess health)
- Agent tool schemas (JSON schemas for all tool inputs/outputs)
- Agent cost tracking (token usage and estimated cost per interaction)
- Kafka consumer service (orchestrates agent pipeline)
- Agent response validation (schema validation before persistence)

**Dependencies**: Phase 2 (API and database layer must be ready)

**Success Criteria**:
- Intent Agent classifies 10 intent categories correctly
- Response Agent generates channel-appropriate responses (email: formal, WhatsApp: <300 chars, web: structured)
- Escalation Agent evaluates 7 mandatory rules + confidence threshold + health signals
- All agent tool calls return structured JSON (no free-form text)
- Agent costs logged per interaction
- Kafka consumer processes messages end-to-end

**Estimated Effort**: High (3-4 weeks)

---

### Phase 4: Channel Integrations

**Goal**: Integrate Gmail, WhatsApp, and web form channels

**Key Deliverables**:
- Gmail integration service (OAuth 2.0, PubSub listener, send via API)
- WhatsApp integration service (Twilio webhook, signature verification, send via API)
- Next.js web support form (customer-facing UI, API route for submissions)
- Channel-specific message publishers (publish to Kafka `inbound.*` topics)
- Channel-specific response senders (read from `responses.generated` topic)
- Webhook signature verification (Twilio, Gmail PubSub)
- Rate limiting (100 req/min per customer)

**Dependencies**: Phase 3 (agent pipeline must be functional)

**Success Criteria**:
- Gmail integration receives emails via PubSub and publishes to Kafka
- WhatsApp integration receives messages via webhook and publishes to Kafka
- Web form accepts submissions and publishes to Kafka
- All channels verify signatures/authentication correctly
- Responses sent back through correct channel
- Rate limiting enforced

**Estimated Effort**: High (2-3 weeks)

---

### Phase 5: Observability & Monitoring

**Goal**: Complete observability stack with metrics, logs, and traces

**Key Deliverables**:
- Prometheus deployment with service discovery
- Grafana dashboards (latency, throughput, error rate, Kafka lag)
- OpenTelemetry collector and tracing
- Alert rules (error rate > 5%, p95 latency > 2s, Kafka lag > 1000)
- Log aggregation (30-day retention)
- Distributed tracing with correlation IDs
- Observability validation tests

**Dependencies**: Phase 4 (all services must be running)

**Success Criteria**:
- All services emit Prometheus metrics
- Grafana dashboards display real-time metrics
- Distributed traces show end-to-end request flow
- Alerts fire correctly when thresholds exceeded
- Correlation IDs flow through all services and events
- 100% observability coverage (all services instrumented)

**Estimated Effort**: Medium (1-2 weeks)

---

### Phase 6: Kubernetes Deployment & Testing

**Goal**: Deploy to Kubernetes and prepare for 24-hour test

**Key Deliverables**:
- Kubernetes manifests for all services (Deployment, Service, ConfigMap, Secret, HPA)
- Helm charts (optional but recommended)
- Resource limits and requests defined
- HorizontalPodAutoscaler configurations (target: 70% CPU)
- Integration tests (all service boundaries)
- E2E tests (all 3 channels)
- Load tests (1000 msg/min for 10 minutes)
- Security audit (secrets, webhooks, PII encryption, SQL injection)
- 24-hour test plan and execution
- Performance tuning based on test results

**Dependencies**: Phase 5 (observability must be in place to monitor test)

**Success Criteria**:
- All services deploy to Kubernetes successfully
- Services auto-scale under load
- Integration tests pass (all service boundaries)
- E2E tests pass (all 3 channels)
- Load test passes (1000 msg/min, < 5% error rate, p95 < 3s)
- Security audit passes (all 4 checks)
- 24-hour test passes (all 10 success criteria from spec)

**Estimated Effort**: High (3-4 weeks)

---

## Total Estimated Effort

**Total Duration**: 12-18 weeks (3-4.5 months)

**Breakdown by Phase**:
- Phase 1 (Foundation): 1-2 weeks
- Phase 2 (Core API): 2-3 weeks
- Phase 3 (Agents): 3-4 weeks
- Phase 4 (Channels): 2-3 weeks
- Phase 5 (Observability): 1-2 weeks
- Phase 6 (K8s + Testing): 3-4 weeks

**Critical Path**: Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6 (sequential dependencies)

**Parallelization Opportunities**:
- Phase 4 channel integrations can be developed in parallel (Gmail, WhatsApp, Web form by different developers)
- Phase 5 observability can start during Phase 4 (instrument services as they're built)
- Phase 6 K8s manifests can be drafted during Phase 5

---

## Technical Approach

### Migration from Phase 1 (JSON → PostgreSQL)

**Strategy**: One-time migration script, not continuous sync

1. **Extract Phase 1 data**:
   - Read all JSON files from Phase 1 `data/` directory
   - Parse customer profiles, tickets, interactions, memory

2. **Transform to Phase 2 schema**:
   - Map Phase 1 customer IDs to PostgreSQL UUIDs
   - Convert Phase 1 ticket format to new schema
   - Migrate interaction history with channel information
   - Transform memory structure to JSONB columns

3. **Load into PostgreSQL**:
   - Use bulk insert with transaction (all-or-nothing)
   - Encrypt PII fields (names, emails, phone numbers)
   - Validate foreign key relationships
   - Create indexes after bulk load

4. **Validation**:
   - Compare record counts (Phase 1 JSON vs PostgreSQL)
   - Spot-check 10 random customers for data integrity
   - Verify all Phase 1 test messages can be processed in Phase 2

**Migration Script**: `database/migrations/migrate_phase1_data.py`

**Rollback Plan**: Keep Phase 1 JSON files as backup; migration script is idempotent (can re-run)

---

### Agent Tool Design Strategy

**Principle**: Tools are the interface between agents and system state

**Tool Categories**:

1. **Database Tools** (read-only for agents):
   - `get_customer_history(customer_id)` → returns interaction history
   - `get_open_tickets(customer_id)` → returns open tickets
   - `get_customer_memory(customer_id)` → returns memory state

2. **Knowledge Base Tools**:
   - `search_kb(keywords: list[str])` → returns top-3 articles with citations
   - `get_kb_article(article_id)` → returns full article content

3. **Escalation Tools**:
   - `check_escalation_rules(analysis, history)` → returns escalation decision
   - `calculate_confidence(analysis)` → returns confidence score
   - `assess_customer_health(history, memory)` → returns health flags

4. **Response Tools**:
   - `format_response(channel, content, citations)` → returns formatted response
   - `validate_response(response, channel)` → validates format/length

**Tool Schema Format** (JSON Schema):
```json
{
  "name": "search_kb",
  "description": "Search knowledge base for relevant articles",
  "parameters": {
    "type": "object",
    "properties": {
      "keywords": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Keywords extracted from customer message"
      }
    },
    "required": ["keywords"]
  },
  "returns": {
    "type": "array",
    "items": {
      "type": "object",
      "properties": {
        "article_id": {"type": "string"},
        "title": {"type": "string"},
        "relevance_score": {"type": "number"}
      }
    }
  }
}
```

**Tool Implementation**: All tools in `services/agents/src/tools/` with unit tests

---

### Event-Driven Flow Implementation

**Kafka Topic Design**:

| Topic | Partitions | Replication | Retention | Purpose |
|-------|-----------|-------------|-----------|---------|
| `inbound.email` | 3 | 3 | 7 days | Gmail messages |
| `inbound.whatsapp` | 3 | 3 | 7 days | Twilio WhatsApp |
| `inbound.webform` | 3 | 3 | 7 days | Web form submissions |
| `tickets.created` | 3 | 3 | 30 days | New ticket events |
| `tickets.escalated` | 3 | 3 | 30 days | Escalation events |
| `responses.generated` | 3 | 3 | 7 days | Agent responses |
| `memory.updated` | 3 | 3 | 7 days | Memory changes |

**Event Schema** (all events):
```json
{
  "correlation_id": "uuid",
  "timestamp": "ISO 8601",
  "schema_version": "1.0",
  "event_type": "inbound.email | tickets.created | ...",
  "payload": { ... }
}
```

**Consumer Strategy**:
- Kafka consumer service subscribes to `inbound.*` topics
- Consumer group ID: `phase2-consumer-group`
- Manual offset commit after successful processing
- Error handling: publish to dead-letter queue after 3 retries
- Idempotency: check for duplicate correlation IDs before processing

**Producer Strategy**:
- All services use Kafka producer with `acks=all` (wait for all replicas)
- Retry on transient failures (max 3 retries with exponential backoff)
- Correlation ID propagated from inbound message to all downstream events

---

### Deployment Strategy

**Local Development** (Docker Compose):
1. Start infrastructure: `docker-compose up -d postgres kafka`
2. Run migrations: `docker-compose run api alembic upgrade head`
3. Start services: `docker-compose up -d`
4. Access web form: `http://localhost:3000`
5. Access Grafana: `http://localhost:3001`

**Kubernetes Deployment**:
1. **Namespace**: `phase2-crm`
2. **Secrets**: Create from `.env` file or external vault
3. **ConfigMaps**: Kafka brokers, database host, service URLs
4. **StatefulSets**: PostgreSQL, Kafka (persistent volumes)
5. **Deployments**: All services (API, agents, consumers, integrations, web)
6. **Services**: ClusterIP for internal, LoadBalancer for web form
7. **Ingress**: HTTPS termination, routing to web form and API
8. **HPA**: Auto-scaling for API, agents, consumers

**Deployment Order**:
1. PostgreSQL StatefulSet
2. Kafka StatefulSet
3. Run database migrations (Job)
4. Deploy services (API, agents, consumers, integrations)
5. Deploy web app
6. Deploy observability (Prometheus, Grafana)
7. Verify health checks
8. Run smoke tests

**Rollback Strategy**:
- Keep previous Docker images tagged
- Kubernetes rollout undo: `kubectl rollout undo deployment/<service>`
- Database migrations: reversible with `alembic downgrade`
- Kafka: replay from earlier offset if needed

---

## Risk Mitigation Plan

### Risk 1: OpenAI API Rate Limits and Costs

**Mitigation Actions**:
1. **Request Queuing**: Implement queue with exponential backoff (1s, 2s, 4s, 8s, 16s max)
2. **Cost Monitoring**: Set up alerts for daily cost > $100, weekly > $500
3. **Caching**: Cache agent responses for identical messages (TTL: 1 hour)
4. **Circuit Breaker**: Fail fast after 3 consecutive rate limit errors, retry after 60s
5. **Spending Limits**: Pre-purchase $1000 OpenAI credits, set hard limit in API key

**Validation**: Load test with 1000 msg/min to verify rate limit handling

---

### Risk 2: Kafka Message Loss During Failures

**Mitigation Actions**:
1. **Replication**: All topics have replication factor 3
2. **Producer Acks**: Use `acks=all` (wait for all replicas to acknowledge)
3. **Consumer Offsets**: Manual commit only after successful processing
4. **Monitoring**: Alert on under-replicated partitions
5. **Failure Testing**: Kill broker during integration tests, verify no message loss

**Validation**: Integration test that kills Kafka broker mid-processing

---

### Risk 3: Database Performance Bottleneck

**Mitigation Actions**:
1. **Connection Pooling**: Min 10, max 50 connections per service
2. **Indexes**: Add indexes on all foreign keys and frequently queried columns
3. **Query Optimization**: Monitor slow query log, optimize queries > 100ms
4. **Read Replicas**: Add read replica if customer history lookups become bottleneck
5. **Caching**: Cache KB articles in Redis (if needed)

**Validation**: Load test database separately with 1000 queries/min

---

### Risk 4: Cross-Channel Memory Race Conditions

**Mitigation Actions**:
1. **Row-Level Locking**: Use `SELECT FOR UPDATE` for memory updates
2. **Optimistic Locking**: Add version number to customer_memory table
3. **Atomic Updates**: All memory updates in single transaction
4. **Integration Tests**: Test concurrent memory updates from multiple channels
5. **Monitoring**: Alert on deadlocks and lock timeouts

**Validation**: Integration test with 10 concurrent memory updates for same customer

---

### Risk 5: 24-Hour Test Infrastructure Stability

**Mitigation Actions**:
1. **Dedicated Environment**: Run test in isolated K8s namespace
2. **Infrastructure Monitoring**: Monitor node health, disk space, network
3. **Rollback Plan**: Keep previous stable version ready to deploy
4. **On-Call Support**: Schedule test with on-call engineer available
5. **Progressive Testing**: Run 4-hour test, then 8-hour test before 24-hour test
6. **Failure Documentation**: Document all infrastructure dependencies and failure modes

**Validation**: Run 8-hour test successfully before attempting 24-hour test

---

## Testing Strategy

### Unit Testing (80% Coverage Target)

**Scope**: All business logic functions in each service

**Tools**: pytest (Python), Jest (Next.js)

**Approach**:
- Test each agent tool independently with mocked dependencies
- Test database query functions with in-memory SQLite
- Test Kafka producers/consumers with mocked Kafka client
- Test API endpoints with FastAPI TestClient
- Run on every commit (pre-commit hook)

**Example**:
```python
def test_search_kb_returns_top_3_articles():
    kb_tool = SearchKBTool(mock_db)
    results = kb_tool.search(keywords=["password", "reset"])
    assert len(results) == 3
    assert results[0]["relevance_score"] > results[1]["relevance_score"]
```

---

### Integration Testing (All Service Boundaries)

**Scope**: Test interactions between services via Kafka and database

**Tools**: pytest with Docker Compose (spin up real PostgreSQL + Kafka)

**Approach**:
- Test Kafka producer → consumer flow
- Test agent tool → database query flow
- Test end-to-end message processing (inbound → agent → response)
- Run on every PR

**Example**:
```python
def test_inbound_email_to_response_flow():
    # Publish to inbound.email topic
    producer.send("inbound.email", email_message)
    
    # Wait for response in responses.generated topic
    response = consumer.poll(timeout=5000)
    
    assert response["channel"] == "email"
    assert response["ticket_id"].startswith("TICKET-")
```

---

### Contract Testing (All API Endpoints)

**Scope**: Validate API endpoints against OpenAPI schema

**Tools**: pytest with OpenAPI validator

**Approach**:
- Generate OpenAPI schema from FastAPI
- Validate all request/response payloads against schema
- Test all error responses (400, 401, 403, 404, 500)
- Run on every PR

**Example**:
```python
def test_web_form_endpoint_matches_openapi_schema():
    response = client.post("/api/support", json=form_data)
    validate_response(response, openapi_schema, "/api/support", "POST")
```

---

### E2E Testing (Critical User Journeys)

**Scope**: Test all 3 channels end-to-end in deployed environment

**Tools**: pytest with real channel APIs (Gmail, Twilio sandbox, web form)

**Approach**:
- Send real email via Gmail API, verify response received
- Send real WhatsApp message via Twilio sandbox, verify response
- Submit real web form, verify response
- Verify cross-channel memory continuity
- Run nightly

**Example**:
```python
def test_email_channel_end_to_end():
    # Send email via Gmail API
    gmail_client.send(to="test@example.com", subject="Password reset", body="How do I reset my password?")
    
    # Wait for response (poll inbox)
    response_email = gmail_client.wait_for_reply(timeout=30)
    
    assert "password reset" in response_email.body.lower()
    assert "TICKET-" in response_email.body
```

---

### Load Testing (Scalability Validation)

**Scope**: Validate system handles 1000 msg/min for 10 minutes

**Tools**: Locust (Python load testing framework)

**Approach**:
- Simulate 1000 messages/minute across all 3 channels (333/channel/min)
- Ramp up over 2 minutes, sustain for 10 minutes, ramp down over 2 minutes
- Monitor p95/p99 latency, error rate, Kafka lag, database connections
- Verify auto-scaling behavior (services scale up and down)
- Run weekly

**Example**:
```python
class MessageLoadTest(HttpUser):
    wait_time = between(0.1, 0.2)  # 5-10 req/sec per user
    
    @task
    def submit_web_form(self):
        self.client.post("/api/support", json=random_message())
```

---

### 24-Hour Test Validation

**Preparation**:
1. Run all unit, integration, contract, E2E tests (must pass)
2. Run 4-hour load test (must pass)
3. Run 8-hour load test (must pass)
4. Review and tune based on 8-hour test results
5. Schedule 24-hour test with on-call support

**Execution**:
1. Deploy to dedicated K8s namespace
2. Start observability dashboards (Grafana)
3. Start load generator (1000 msg/min sustained)
4. Monitor continuously (alerts, dashboards, logs)
5. Document any incidents or anomalies
6. Collect metrics every hour

**Success Criteria** (from spec):
- SC-001: p95 latency < 2s ✓
- SC-002: 99.9% uptime (max 43s downtime) ✓
- SC-003: Escalation rate 15-40% ✓
- SC-004: Cross-channel memory continuity 100% ✓
- SC-005: Zero message loss ✓
- SC-006: 100% citation compliance ✓
- SC-007: Auto-scaling works ✓
- SC-008: Security audit passes ✓
- SC-009: 100% observability coverage ✓
- SC-010: 1000 msg/min, < 5% error rate, p95 < 3s ✓

**Post-Test**:
1. Generate performance report
2. Analyze any incidents
3. Document lessons learned
4. Create improvement backlog for Phase 3

---

## Rollback & Safety Measures

### Pre-Deployment Safety

1. **Feature Flags**: Use environment variables to enable/disable features
2. **Canary Deployments**: Deploy to 10% of pods first, monitor for 1 hour
3. **Smoke Tests**: Run automated smoke tests after each deployment
4. **Rollback Plan**: Document rollback steps for each phase

### During Deployment

1. **Health Checks**: Monitor health endpoints continuously
2. **Gradual Rollout**: Deploy services one at a time, verify each
3. **Database Migrations**: Test migrations on copy of production data first
4. **Kafka Topic Creation**: Create topics before deploying consumers

### Rollback Triggers

**Automatic Rollback** (if any):
- Health checks fail for > 5 minutes
- Error rate > 10% for > 5 minutes
- p95 latency > 5s for > 5 minutes

**Manual Rollback** (if any):
- Data corruption detected
- Security vulnerability discovered
- Critical bug affecting customer experience

### Rollback Procedures

**Service Rollback**:
```bash
kubectl rollout undo deployment/<service> -n phase2-crm
kubectl rollout status deployment/<service> -n phase2-crm
```

**Database Rollback**:
```bash
# Rollback last migration
docker-compose run api alembic downgrade -1

# Rollback to specific version
docker-compose run api alembic downgrade <revision>
```

**Kafka Rollback**:
```bash
# Reset consumer group to earlier offset
kafka-consumer-groups --bootstrap-server localhost:9092 \
  --group phase2-consumer-group \
  --topic inbound.email \
  --reset-offsets --to-datetime 2026-04-03T00:00:00.000 \
  --execute
```

### Data Safety

1. **Database Backups**: Automated backups every 6 hours, 30-day retention
2. **Kafka Retention**: 7-30 days retention allows replay
3. **Audit Logs**: All PII access logged for compliance
4. **Soft Deletes**: Customer and ticket deletions use `deleted_at` column

---

This plan provides the roadmap for implementing Phase 2: Specialization while strictly following the constitution and specification.
