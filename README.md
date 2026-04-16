# Hackathon-5-CRM-Digital-FTE-Factory-Phase-2-Specialization

**Phase 2: Specialization** of the CRM Digital FTE Factory Project.

### Project Overview
This is the production-grade implementation of a Customer Success AI Employee (Digital FTE) that can handle customer inquiries across multiple channels (Email, WhatsApp, Web Form).

### Tech Stack
- **Backend**: FastAPI + Python
- **Database**: PostgreSQL
- **Message Broker**: Kafka (3 brokers)
- **Deployment**: Docker Compose + Kubernetes manifests
- **Agents**: Intent, Response & Escalation Agents (placeholder ready for OpenAI Agents SDK)

### Current Status
- Basic API with CRUD operations for Customers and Tickets
- Database schema with proper relationships
- Docker Compose setup (Postgres + Kafka cluster)
- Kubernetes deployment manifests (Deployments, Services, HPAs)
- Error handling and basic validation implemented

### Local Setup
```bash
cd deployments
docker compose up -d
```
API will be available at: http://localhost:8000
Swagger UI: http://localhost:8000/docs

### Repository Structure

- `services/api/` → FastAPI backend
- `services/agents/` → AI agent layer
- `services/kafka-consumer/` → Kafka consumer service
- `deployments/k8s/` → Kubernetes manifests
- `database/` → Schema and migrations
- `specs/` → Specifications and tasks

Phase 2 Complete — Ready for Phase 3 (Full Channel Integrations + 24-hour Test)
