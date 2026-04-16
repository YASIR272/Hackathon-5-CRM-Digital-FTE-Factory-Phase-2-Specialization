"""Kafka Consumer entry point."""

from .config import KafkaConsumerConfig
from .consumer import Consumer


def main():
    """Start the Kafka consumer."""
    config = KafkaConsumerConfig()
    consumer = Consumer(config)
    consumer.start()


if __name__ == "__main__":
    main()
