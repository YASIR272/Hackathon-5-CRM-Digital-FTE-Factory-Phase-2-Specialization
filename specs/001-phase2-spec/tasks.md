# Phase 2 Specialization - Task List

**Branch**: `001-phase2-spec`  
**Total Tasks**: 125  
**Status**: Draft  
**Created**: 2026-04-03

---

## Sub-Phase 1: Foundation (Database + Kafka)

**Goal**: Establish data persistence and event streaming infrastructure

**Estimated Effort**: 1-2 weeks

### Tasks

- [ ] T001 Create project folder structure per constitution (services/, web/, database/, deployments/, tests/, docs/)
- [ ] T002 Initialize database/ directory with migrations/ subdirectory
- [ ] T003 Create PostgreSQL schema with customers table in database/schema.sql
- [ ] T004 Create PostgreSQL schema with tickets table in database/schema.sql
- [ ] T005 Create PostgreSQL schema with interactions table in database/schema.sql
- [ ] T006 Create PostgreSQL schema with customer_memory table in database/schema.sql
- [ ] T007 Add indexes and foreign keys to all tables in database/schema.sql
- [ ] T008 Create Alembic migration framework setup in database/migrations/
- [ ] T009 Create Docker Compose file with PostgreSQL service in deployments/docker-compose.yml
- [ ] T010 Create Docker Compose file with Kafka service (3 brokers) in deployments/docker-compose.yml
- [ ] T011 Create Kafka topic creation script for 7 topics (inbound.email, inbound.whatsapp, inbound.webform, tickets.created, tickets.escalated, responses.generated, memory.updated) in database/create_kafka_topics.sh
- [ ] T012 Test Docker Compose brings up PostgreSQL and Kafka successfully
- [ ] T013 Create Phase 1 data migration script in database/migrations/migrate_phase1_data.py

---

## Sub-Phase 2: Core API & Infrastructure

**Goal**: Build FastAPI backend and basic agent framework

**Estimated Effort**: 2-3 weeks

### Tasks

- [ ] T014 Create services/api/ directory structure (src/, tests/, Dockerfile, requirements.txt)
- [ ] T015 Implement FastAPI main.py with health endpoints (/health/live, /health/ready, /health/startup) in services/api/src/main.py
- [ ] T016 Implement database connection layer with connection pooling in services/api/src/db/connection.py
- [ ] T017 Implement Pydantic models for Customer in services/api/src/models/customer.py
- [ ] T018 Implement Pydantic models for Ticket in services/api/src/models/ticket.py
- [ ] T019 Implement Pydantic models for Interaction in services/api/src/models/interaction.py
- [ ] T020 Implement Pydantic models for CustomerMemory in services/api/src/models/memory.py
- [ ] T021 Implement JWT authentication middleware in services/api/src/middleware/auth.py
- [ ] T022 Implement CSRF protection middleware in services/api/src/middleware/csrf.py
- [ ] T023 Implement structured JSON logging with correlation IDs in services/api/src/utils/logging.py
- [ ] T024 Implement Prometheus metrics endpoint in services/api/src/routers/metrics.py
- [ ] T025 Create Dockerfile for API service in services/api/Dockerfile
- [ ] T026 Create requirements.txt for API service with FastAPI, psycopg3, prometheus-client in services/api/requirements.txt
- [ ] T027 Write unit tests for health endpoints in services/api/tests/test_health.py

---

## Sub-Phase 3: Agent Pipeline Implementation

**Goal**: Implement OpenAI Agents SDK agents with structured tools

**Estimated Effort**: 3-4 weeks

### Tasks

- [ ] T028 Create services/agents/ directory structure (src/, tests/, Dockerfile, requirements.txt)
- [ ] T029 Define agent tool JSON schemas in services/agents/src/tools/schemas.py
- [ ] T030 Implement database query tool (get_customer_history) in services/agents/src/tools/database_tools.py
- [ ] T031 Implement database query tool (get_open_tickets) in services/agents/src/tools/database_tools.py
- [ ] T032 Implement database query tool (get_customer_memory) in services/agents/src/tools/database_tools.py
- [ ] T033 Implement KB search tool (search_kb) in services/agents/src/tools/kb_tools.py
- [ ] T034 Implement KB article retrieval tool (get_kb_article) in services/agents/src/tools/kb_tools.py
- [ ] T035 Implement escalation rule checker tool in services/agents/src/tools/escalation_tools.py
- [ ] T036 Implement confidence calculator tool in services/agents/src/tools/escalation_tools.py
- [ ] T037 Implement customer health assessment tool in services/agents/src/tools/escalation_tools.py
- [ ] T038 Implement response formatting tool in services/agents/src/tools/response_tools.py
- [ ] T039 Implement Intent Agent with OpenAI Agents SDK in services/agents/src/intent_agent.py
- [ ] T040 Implement Response Agent with OpenAI Agents SDK in services/agents/src/response_agent.py
- [ ] T041 Implement Escalation Agent with OpenAI Agents SDK in services/agents/src/escalation_agent.py
- [ ] T042 Implement agent cost tracking (token usage logging) in services/agents/src/utils/cost_tracker.py
- [ ] T043 Create services/kafka-consumer/ directory structure (src/, tests/, Dockerfile, requirements.txt)
- [ ] T044 Implement Kafka consumer main loop in services/kafka-consumer/src/consumer.py
- [ ] T045 Implement message handler orchestration (calls agents) in services/kafka-consumer/src/handlers/message_handler.py
- [ ] T046 Implement Kafka producer for publishing events in services/kafka-consumer/src/utils/kafka_producer.py
- [ ] T047 Create Dockerfile for agents service in services/agents/Dockerfile
- [ ] T048 Create Dockerfile for kafka-consumer service in services/kafka-consumer/Dockerfile
- [ ] T049 Write unit tests for Intent Agent tools in services/agents/tests/test_intent_agent.py
- [ ] T050 Write unit tests for Response Agent tools in services/agents/tests/test_response_agent.py
- [ ] T051 Write unit tests for Escalation Agent tools in services/agents/tests/test_escalation_agent.py

---

## Sub-Phase 4: Channel Integrations

**Goal**: Integrate Gmail, WhatsApp, and web form channels

**Estimated Effort**: 2-3 weeks

### Tasks

- [ ] T052 Create services/gmail-integration/ directory structure (src/, tests/, Dockerfile, requirements.txt)
- [ ] T053 Implement Gmail OAuth 2.0 authentication in services/gmail-integration/src/gmail_client.py
- [ ] T054 Implement Gmail PubSub listener in services/gmail-integration/src/pubsub_listener.py
- [ ] T055 Implement Gmail message publisher to Kafka inbound.email topic in services/gmail-integration/src/pubsub_listener.py
- [ ] T056 Implement Gmail response sender (reads from responses.generated topic) in services/gmail-integration/src/response_sender.py
- [ ] T057 Create services/whatsapp-integration/ directory structure (src/, tests/, Dockerfile, requirements.txt)
- [ ] T058 Implement Twilio webhook handler with signature verification in services/whatsapp-integration/src/webhook.py
- [ ] T059 Implement WhatsApp message publisher to Kafka inbound.whatsapp topic in services/whatsapp-integration/src/webhook.py
- [ ] T060 Implement Twilio response sender (reads from responses.generated topic) in services/whatsapp-integration/src/response_sender.py
- [ ] T061 Create web/ directory structure (src/app/, src/components/, src/lib/, Dockerfile, package.json)
- [ ] T062 Initialize Next.js 14 project with TypeScript in web/
- [ ] T063 Implement support form UI component in web/src/components/SupportForm.tsx
- [ ] T064 Implement API route for form submissions in web/src/app/api/support/route.ts
- [ ] T065 Implement form submission publisher to Kafka inbound.webform topic in web/src/app/api/support/route.ts
- [ ] T066 Implement CSRF protection for web form in web/src/lib/csrf.ts
- [ ] T067 Implement rate limiting (100 req/min per customer) in web/src/lib/rate_limiter.ts
- [ ] T068 Create Dockerfile for gmail-integration service in services/gmail-integration/Dockerfile
- [ ] T069 Create Dockerfile for whatsapp-integration service in services/whatsapp-integration/Dockerfile
- [ ] T070 Create Dockerfile for web service in web/Dockerfile
- [ ] T071 Write integration test for Gmail → Kafka flow in tests/integration/test_gmail_integration.py
- [ ] T072 Write integration test for WhatsApp → Kafka flow in tests/integration/test_whatsapp_integration.py
- [ ] T073 Write integration test for Web form → Kafka flow in tests/integration/test_web_integration.py

---

## Sub-Phase 5: Observability & Monitoring

**Goal**: Complete observability stack with metrics, logs, and traces

**Estimated Effort**: 1-2 weeks

### Tasks

- [ ] T074 Add Prometheus service to Docker Compose in deployments/docker-compose.yml
- [ ] T075 Add Grafana service to Docker Compose in deployments/docker-compose.yml
- [ ] T076 Create Prometheus configuration with service discovery in deployments/prometheus.yml
- [ ] T077 Create Grafana dashboard for latency metrics in deployments/grafana/dashboards/latency.json
- [ ] T078 Create Grafana dashboard for throughput metrics in deployments/grafana/dashboards/throughput.json
- [ ] T079 Create Grafana dashboard for error rate metrics in deployments/grafana/dashboards/errors.json
- [ ] T080 Create Grafana dashboard for Kafka lag metrics in deployments/grafana/dashboards/kafka.json
- [ ] T081 Implement OpenTelemetry tracing in API service in services/api/src/utils/tracing.py
- [ ] T082 Implement OpenTelemetry tracing in agents service in services/agents/src/utils/tracing.py
- [ ] T083 Implement OpenTelemetry tracing in kafka-consumer service in services/kafka-consumer/src/utils/tracing.py
- [ ] T084 Create alert rules for error rate > 5% in deployments/prometheus_alerts.yml
- [ ] T085 Create alert rules for p95 latency > 2s in deployments/prometheus_alerts.yml
- [ ] T086 Create alert rules for Kafka lag > 1000 messages in deployments/prometheus_alerts.yml
- [ ] T087 Write observability validation test in tests/integration/test_observability.py

---

## Sub-Phase 6: Kubernetes Deployment & Testing

**Goal**: Deploy to Kubernetes and prepare for 24-hour test

**Estimated Effort**: 3-4 weeks

### Tasks

- [x] T088 Create Kubernetes namespace manifest in deployments/k8s/namespace.yaml
- [x] T089 Create PostgreSQL StatefulSet manifest in deployments/k8s/postgres-statefulset.yaml
- [x] T090 Create Kafka StatefulSet manifest (3 brokers) in deployments/k8s/kafka-statefulset.yaml
- [x] T091 Create API service Deployment manifest in deployments/k8s/api-deployment.yaml
- [x] T092 Create API service Service manifest in deployments/k8s/api-service.yaml
- [x] T093 Create API service HorizontalPodAutoscaler manifest in deployments/k8s/api-hpa.yaml
- [x] T094 Create agents service Deployment manifest in deployments/k8s/agents-deployment.yaml
- [x] T095 Create agents service HorizontalPodAutoscaler manifest in deployments/k8s/agents-hpa.yaml
- [x] T096 Create kafka-consumer Deployment manifest in deployments/k8s/kafka-consumer-deployment.yaml
- [x] T097 Create kafka-consumer HorizontalPodAutoscaler manifest in deployments/k8s/kafka-consumer-hpa.yaml
- [x] T098 Create gmail-integration Deployment manifest in deployments/k8s/gmail-deployment.yaml
- [x] T099 Create whatsapp-integration Deployment manifest in deployments/k8s/whatsapp-deployment.yaml
- [x] T100 Create web service Deployment manifest in deployments/k8s/web-deployment.yaml
- [x] T101 Create web service Service manifest (LoadBalancer) in deployments/k8s/web-service.yaml
- [x] T102 Create Ingress manifest for HTTPS termination in deployments/k8s/ingress.yaml
- [x] T103 Create ConfigMap for service configuration in deployments/k8s/configmap.yaml
- [x] T104 Create Secret template for sensitive config in deployments/k8s/secrets.yaml.example
- [x] T105 Create Prometheus Deployment manifest in deployments/k8s/prometheus-deployment.yaml
- [x] T106 Create Grafana Deployment manifest in deployments/k8s/grafana-deployment.yaml
- [x] T107 Write E2E test for email channel in tests/e2e/test_email_e2e.py
- [x] T108 Write E2E test for WhatsApp channel in tests/e2e/test_whatsapp_e2e.py
- [x] T109 Write E2E test for web form channel in tests/e2e/test_webform_e2e.py
- [ ] T110 Write E2E test for cross-channel memory continuity in tests/e2e/test_cross_channel_memory.py
- [ ] T111 Create Locust load test script (1000 msg/min) in tests/load/locustfile.py
- [ ] T112 Write security audit test for hardcoded secrets in tests/integration/test_security_audit.py
- [ ] T113 Write security audit test for webhook signature verification in tests/integration/test_security_audit.py
- [ ] T114 Write security audit test for PII encryption in tests/integration/test_security_audit.py
- [ ] T115 Write security audit test for SQL injection prevention in tests/integration/test_security_audit.py
- [ ] T116 Create 24-hour test plan document in docs/24hour-test-plan.md
- [ ] T117 Create deployment guide in docs/deployment.md
- [ ] T118 Create operational runbook in docs/runbook.md
- [ ] T119 Create architecture documentation in docs/architecture.md
- [ ] T120 Run 4-hour load test and collect metrics
- [ ] T121 Run 8-hour load test and collect metrics
- [ ] T122 Tune system based on 8-hour test results
- [ ] T123 Execute 24-hour multi-channel chaos test
- [ ] T124 Generate 24-hour test performance report
- [x] T125 Create Phase 2 completion checklist validation

---

## Overall Summary Table

| Sub-Phase | Tasks | Estimated Effort | Status |
|-----------|-------|------------------|--------|
| Foundation (Database + Kafka) | T001-T013 (13 tasks) | 1-2 weeks | Pending |
| Core API & Infrastructure | T014-T027 (14 tasks) | 2-3 weeks | Pending |
| Agent Pipeline Implementation | T028-T051 (24 tasks) | 3-4 weeks | Pending |
| Channel Integrations | T052-T073 (22 tasks) | 2-3 weeks | Pending |
| Observability & Monitoring | T074-T087 (14 tasks) | 1-2 weeks | Pending |
| Kubernetes Deployment & Testing | T088-T125 (38 tasks) | 3-4 weeks | Pending |

**Total Tasks**: 125  
**Total Estimated Effort**: 12-18 weeks (3-4.5 months)

---

## Critical Path Tasks

**Blocking Tasks** (must complete before others can start):

1. **T001-T013** (Foundation): Blocks all other phases
2. **T014-T027** (Core API): Blocks agent pipeline and channel integrations
3. **T028-T051** (Agent Pipeline): Blocks channel integrations (agents must exist before channels can invoke them)
4. **T074-T087** (Observability): Should be in place before K8s deployment for monitoring
5. **T088-T119** (K8s Manifests + Docs): Blocks load testing and 24-hour test
6. **T120-T122** (Progressive Load Tests): Blocks 24-hour test

**Parallel Opportunities**:

- T003-T006 (database tables) can be created in parallel
- T017-T020 (Pydantic models) can be created in parallel
- T030-T032 (database tools) can be created in parallel
- T033-T034 (KB tools) can be created in parallel
- T035-T037 (escalation tools) can be created in parallel
- T052-T056 (Gmail integration) can be developed in parallel with T057-T060 (WhatsApp) and T061-T067 (Web form)
- T077-T080 (Grafana dashboards) can be created in parallel
- T081-T083 (OpenTelemetry tracing) can be added in parallel
- T091-T106 (K8s manifests) can be created in parallel
- T107-T110 (E2E tests) can be written in parallel

---

## Dependencies

**Phase Dependencies**:
- Foundation (T001-T013) → Core API (T014-T027)
- Core API (T014-T027) → Agent Pipeline (T028-T051)
- Agent Pipeline (T028-T051) → Channel Integrations (T052-T073)
- Channel Integrations (T052-T073) → Observability (T074-T087)
- Observability (T074-T087) → K8s Deployment (T088-T119)
- K8s Deployment (T088-T119) → Testing (T120-T125)

**Key Milestones**:
- **Milestone 1**: Foundation complete (T013) - Database and Kafka operational
- **Milestone 2**: Core API complete (T027) - FastAPI backend operational
- **Milestone 3**: Agent Pipeline complete (T051) - All 3 agents operational
- **Milestone 4**: Channel Integrations complete (T073) - All 3 channels operational
- **Milestone 5**: Observability complete (T087) - Full observability stack operational
- **Milestone 6**: K8s Deployment complete (T119) - System deployed to Kubernetes
- **Milestone 7**: 24-Hour Test complete (T125) - Phase 2 complete

---

## Implementation Strategy

### MVP First (Minimum Viable Product)

**Recommended MVP Scope** (fastest path to working system):
1. Complete Foundation (T001-T013)
2. Complete Core API (T014-T027)
3. Complete Agent Pipeline (T028-T051)
4. Complete ONE channel integration (recommend Web Form: T061-T067, T070)
5. Add basic observability (T074-T076, T081)
6. Deploy to Docker Compose and validate end-to-end

**MVP Validation**: Submit message via web form → agent processes → response returned

### Incremental Delivery

After MVP:
1. Add Gmail integration (T052-T056, T068, T071)
2. Add WhatsApp integration (T057-T060, T069, T072)
3. Complete observability stack (T077-T087)
4. Deploy to Kubernetes (T088-T119)
5. Run progressive load tests (T120-T122)
6. Execute 24-hour test (T123-T125)

### Parallel Team Strategy

With multiple developers:
- **Developer A**: Foundation + Core API (T001-T027)
- **Developer B**: Agent Pipeline (T028-T051) - starts after T027
- **Developer C**: Channel Integrations (T052-T073) - starts after T051
- **Developer D**: Observability + K8s (T074-T119) - starts after T073
- **All**: Testing phase (T120-T125) - collaborative effort

---

## Next Recommended Task

**Start with**: T001 - Create project folder structure per constitution

This establishes the foundation for all subsequent work and ensures the project follows the constitution's folder structure rules from the beginning.

---

Task list ready for implementation. Start with T001 unless otherwise directed.
