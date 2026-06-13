"""Kafka Consumer entry point."""

import logging
import sys
from pathlib import Path

from .config import KafkaConsumerConfig
from .consumer import Consumer

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def main():
    """Start the Kafka consumer."""
    try:
        from services._shared.otel import (
            configure_tracing,
            instrument_httpx,
            instrument_kafka,
        )
        from services._shared.otel.instrument import install_log_filter

        configure_tracing(service_name="kafka-consumer")
        instrument_kafka()
        instrument_httpx()
        install_log_filter()
    except ImportError as exc:  # pragma: no cover - defensive
        logger.warning("OTel shared lib unavailable: %s", exc)

    config = KafkaConsumerConfig()
    consumer = Consumer(config)
    consumer.start()


if __name__ == "__main__":
    main()
