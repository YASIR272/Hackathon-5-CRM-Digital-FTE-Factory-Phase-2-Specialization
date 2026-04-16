"""Kafka consumer configuration."""

import os


class KafkaConsumerConfig:
    """Minimal config for Kafka consumer."""

    bootstrap_servers: str = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    group_id: str = os.getenv("KAFKA_GROUP_ID", "crm-consumer-group")
    topics: list = [
        "inbound.email",
        "inbound.whatsapp",
        "inbound.webform",
    ]
