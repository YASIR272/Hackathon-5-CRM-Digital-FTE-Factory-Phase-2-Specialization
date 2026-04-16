"""Kafka consumer class for processing inbound messages."""

from .config import KafkaConsumerConfig


class Consumer:
    """Placeholder Kafka consumer with start/stop lifecycle."""

    def __init__(self, config: KafkaConsumerConfig) -> None:
        self.config = config

    def start(self) -> None:
        # TODO: Connect to Kafka brokers and begin polling topics.
        print(f"Consumer started: {self.config.bootstrap_servers} (placeholder).")

    def stop(self) -> None:
        # TODO: Gracefully close Kafka connections and commit offsets.
        print("Consumer stopped (placeholder).")
