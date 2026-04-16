#!/bin/bash
# Validate Docker Compose services are running and healthy
set -e

CONTAINERS=("crm-postgres" "crm-zookeeper" "crm-kafka-1" "crm-kafka-2" "crm-kafka-3")
FAILED=0

echo "Checking container status..."
for CONTAINER in "${CONTAINERS[@]}"; do
  if docker ps --format '{{.Names}}' | grep -q "^${CONTAINER}$"; then
    echo "  [OK] $CONTAINER is running"
  else
    echo "  [FAIL] $CONTAINER is not running"
    FAILED=1
  fi
done

echo ""
echo "Checking PostgreSQL connection..."
if docker exec crm-postgres pg_isready -U crm_user -d crm_phase2 > /dev/null 2>&1; then
  echo "  [OK] PostgreSQL is accepting connections"
else
  echo "  [FAIL] PostgreSQL is not accepting connections"
  FAILED=1
fi

echo ""
echo "Checking Kafka broker health..."
for PORT in 9092 9093 9094; do
  if docker exec crm-kafka-1 kafka-broker-api-versions --bootstrap-server "localhost:${PORT}" > /dev/null 2>&1; then
    echo "  [OK] Kafka broker on port $PORT is healthy"
  else
    echo "  [FAIL] Kafka broker on port $PORT is not healthy"
    FAILED=1
  fi
done

echo ""
if [ $FAILED -eq 0 ]; then
  echo "All checks passed."
else
  echo "Some checks failed."
  exit 1
fi
