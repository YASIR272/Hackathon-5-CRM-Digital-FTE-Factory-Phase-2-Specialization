#!/bin/bash
# Create Kafka topics for CRM Phase 2
set -e

BROKER="localhost:9092"
REPLICATION=3
PARTITIONS=3

TOPICS=(
  "inbound.email"
  "inbound.whatsapp"
  "inbound.webform"
  "tickets.created"
  "tickets.escalated"
  "responses.generated"
  "memory.updated"
)

for TOPIC in "${TOPICS[@]}"; do
  kafka-topics.sh \
    --bootstrap-server "$BROKER" \
    --create \
    --topic "$TOPIC" \
    --replication-factor "$REPLICATION" \
    --partitions "$PARTITIONS"
done
