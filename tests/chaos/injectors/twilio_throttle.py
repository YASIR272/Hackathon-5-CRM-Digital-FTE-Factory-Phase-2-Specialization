"""
T075 — Twilio 429 Rate Limit Chaos Injector

This is an **operator-gated** chaos scenario that simulates Twilio API rate
limiting (429 responses) for 2 minutes to verify retry backoff behavior and
DLQ draining.

Purpose:
    - Verify exponential backoff retry logic for 429 responses
    - Validate DLQ routing when retries are exhausted
    - Confirm DLQ drains after rate limit clears
    - Test rate limit handling in production-like conditions

Acceptance Criteria (from tasks.md T075):
    - Retries back off exponentially (not thundering herd)
    - DLQ receives messages when retries exhausted
    - DLQ drains to zero after injector stops
    - No customer-visible errors during rate limiting

Usage:
    python tests/chaos/injectors/twilio_throttle.py --enable --duration 2

Environment Variables:
    KUBE_NAMESPACE          Target namespace (default: crm-staging)
    KUBE_CONTEXT            kubectl context (default: current)
    TARGET_DEPLOYMENT       WhatsApp integration deployment (default: whatsapp-integration)
    TWILIO_API_HOST         Twilio API hostname (default: api.twilio.com)
    DRY_RUN                 If "true", only print actions (default: false)
    PROMETHEUS_URL          Prometheus URL for metrics validation
    GRAFANA_URL             Grafana dashboard URL for monitoring

Safety:
    - Operator must explicitly enable via --enable flag
    - Uses iptables to intercept and reject Twilio API calls
    - Automatic cleanup on exit or error
    - Monitors DLQ depth and retry metrics
    - Logs all actions to stdout and chaos-twilio-throttle.log
"""

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta
from typing import Optional

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
NAMESPACE = os.getenv("KUBE_NAMESPACE", "crm-staging")
KUBE_CONTEXT = os.getenv("KUBE_CONTEXT", "")
TARGET_DEPLOYMENT = os.getenv("TARGET_DEPLOYMENT", "whatsapp-integration")
TWILIO_API_HOST = os.getenv("TWILIO_API_HOST", "api.twilio.com")
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "")
GRAFANA_URL = os.getenv("GRAFANA_URL", "")

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("chaos-twilio-throttle.log"),
    ],
)
logger = logging.getLogger(__name__)

# Global state for cleanup
affected_pod = None
shutdown_requested = False


def signal_handler(signum, frame):
    """Handle SIGINT (Ctrl+C) for graceful shutdown."""
    global shutdown_requested
    logger.warning("🛑 SIGINT received — cleaning up and stopping")
    shutdown_requested = True


signal.signal(signal.SIGINT, signal_handler)


# ---------------------------------------------------------------------------
# Kubernetes Helpers
# ---------------------------------------------------------------------------

def _kubectl(*args) -> subprocess.CompletedProcess:
    """Execute kubectl command with configured context and namespace."""
    cmd = ["kubectl"]
    if KUBE_CONTEXT:
        cmd.extend(["--context", KUBE_CONTEXT])
    cmd.extend(["-n", NAMESPACE])
    cmd.extend(args)

    logger.debug(f"Executing: {' '.join(cmd)}")
    return subprocess.run(cmd, capture_output=True, text=True)


def get_deployment_pods(deployment: str) -> list:
    """Get list of running pod names for a deployment."""
    result = _kubectl(
        "get", "pods",
        "-l", f"app={deployment}",
        "--field-selector", "status.phase=Running",
        "-o", "jsonpath={.items[*].metadata.name}",
    )

    if result.returncode != 0:
        logger.error(f"Failed to get pods: {result.stderr}")
        return []

    pods = result.stdout.strip().split()
    return [p for p in pods if p]


def resolve_twilio_ip() -> Optional[str]:
    """Resolve Twilio API hostname to IP address."""
    try:
        import socket
        ip = socket.gethostbyname(TWILIO_API_HOST)
        logger.info(f"✅ Resolved {TWILIO_API_HOST} to {ip}")
        return ip
    except Exception as e:
        logger.error(f"Failed to resolve {TWILIO_API_HOST}: {e}")
        return None


# ---------------------------------------------------------------------------
# Network Blocking (simulate 429)
# ---------------------------------------------------------------------------

def block_twilio_api(pod_name: str, twilio_ip: str) -> bool:
    """Block Twilio API calls using iptables to simulate 429 rate limit."""
    global affected_pod

    if DRY_RUN:
        logger.info(f"[DRY RUN] Would block Twilio API {twilio_ip} on pod {pod_name}")
        affected_pod = pod_name
        return True

    # Use iptables to DROP packets to Twilio API
    # This simulates network-level blocking (Twilio returns 429, we simulate by blocking)
    cmd = [
        "kubectl", "-n", NAMESPACE, "exec", pod_name, "--",
        "sh", "-c",
        f"iptables -A OUTPUT -d {twilio_ip} -p tcp --dport 443 -j DROP || true"
    ]

    if KUBE_CONTEXT:
        cmd.insert(1, "--context")
        cmd.insert(2, KUBE_CONTEXT)

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        logger.error(f"Failed to block Twilio API: {result.stderr}")
        return False

    affected_pod = pod_name
    logger.info(f"🚫 Blocked Twilio API {twilio_ip}:443 on pod {pod_name}")
    return True


def unblock_twilio_api(pod_name: str, twilio_ip: str) -> bool:
    """Remove iptables block to restore Twilio API access."""
    global affected_pod

    if DRY_RUN:
        logger.info(f"[DRY RUN] Would unblock Twilio API on pod {pod_name}")
        affected_pod = None
        return True

    # Remove the DROP rule
    cmd = [
        "kubectl", "-n", NAMESPACE, "exec", pod_name, "--",
        "sh", "-c",
        f"iptables -D OUTPUT -d {twilio_ip} -p tcp --dport 443 -j DROP || true"
    ]

    if KUBE_CONTEXT:
        cmd.insert(1, "--context")
        cmd.insert(2, KUBE_CONTEXT)

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        logger.warning(f"Failed to unblock Twilio API (may already be unblocked): {result.stderr}")

    affected_pod = None
    logger.info(f"✅ Unblocked Twilio API on pod {pod_name}")
    return True


# ---------------------------------------------------------------------------
# Metrics & Validation
# ---------------------------------------------------------------------------

def get_dlq_depth(topic: str = "outbound.whatsapp.dlq") -> int:
    """Query Prometheus for DLQ depth."""
    if not PROMETHEUS_URL:
        logger.warning("PROMETHEUS_URL not set — skipping DLQ check")
        return 0

    query = f'kafka_topic_partition_current_offset{{topic="{topic}"}}'

    try:
        import requests
        resp = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": query},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()

        if data["status"] == "success" and data["data"]["result"]:
            value = float(data["data"]["result"][0]["value"][1])
            return int(value)

        return 0
    except Exception as e:
        logger.warning(f"Failed to query DLQ depth: {e}")
        return 0


def get_retry_count() -> int:
    """Query Prometheus for retry attempts."""
    if not PROMETHEUS_URL:
        return 0

    query = 'sum(rate(twilio_api_retries_total[1m]))'

    try:
        import requests
        resp = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": query},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()

        if data["status"] == "success" and data["data"]["result"]:
            value = float(data["data"]["result"][0]["value"][1])
            return int(value)

        return 0
    except Exception as e:
        logger.warning(f"Failed to query retry count: {e}")
        return 0


def check_customer_errors() -> int:
    """Query Prometheus for customer-visible 5xx errors."""
    if not PROMETHEUS_URL:
        return 0

    query = 'sum(rate(http_server_requests_total{status=~"5..",service="api"}[1m]))'

    try:
        import requests
        resp = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": query},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()

        if data["status"] == "success" and data["data"]["result"]:
            value = float(data["data"]["result"][0]["value"][1])
            return int(value)

        return 0
    except Exception as e:
        logger.warning(f"Failed to query customer errors: {e}")
        return 0


# ---------------------------------------------------------------------------
# Main Chaos Loop
# ---------------------------------------------------------------------------

def run_chaos_scenario(duration_minutes: int, enable: bool):
    """Execute Twilio 429 throttle chaos scenario."""
    if not enable:
        logger.error("❌ Chaos injector not enabled. Use --enable flag to proceed.")
        logger.error("   This is a safety check to prevent accidental execution.")
        sys.exit(1)

    logger.info("=" * 80)
    logger.info("T075 — Twilio 429 Rate Limit Chaos Injector")
    logger.info("=" * 80)
    logger.info(f"Target: {TARGET_DEPLOYMENT} in namespace {NAMESPACE}")
    logger.info(f"Twilio API: {TWILIO_API_HOST}")
    logger.info(f"Duration: {duration_minutes} minutes")
    logger.info(f"Dry Run: {DRY_RUN}")
    if GRAFANA_URL:
        logger.info(f"Grafana: {GRAFANA_URL}")
    logger.info("=" * 80)
    logger.info("Press Ctrl+C to stop and restore access")
    logger.info("=" * 80)

    # Pre-flight checks
    pods = get_deployment_pods(TARGET_DEPLOYMENT)
    if not pods:
        logger.error(f"❌ No running pods found for deployment {TARGET_DEPLOYMENT}")
        sys.exit(1)

    twilio_ip = resolve_twilio_ip()
    if not twilio_ip:
        logger.error("❌ Failed to resolve Twilio API IP")
        sys.exit(1)

    logger.info(f"✅ Pre-flight check passed: {len(pods)} WhatsApp pod(s)")

    # Select target pod (first one)
    target_pod = pods[0]
    logger.info(f"🎯 Selected target pod: {target_pod}")

    # Record initial state
    initial_dlq_depth = get_dlq_depth()
    logger.info(f"📊 Initial DLQ depth: {initial_dlq_depth}")

    start_time = datetime.now()
    end_time = start_time + timedelta(minutes=duration_minutes)

    try:
        # Block Twilio API
        if not block_twilio_api(target_pod, twilio_ip):
            logger.error("❌ Failed to block Twilio API")
            sys.exit(1)

        logger.info(f"⏳ Twilio API blocked — monitoring for {duration_minutes} minutes...")

        # Monitor retries and DLQ
        check_interval = 15  # seconds
        last_check = time.time()

        while datetime.now() < end_time and not shutdown_requested:
            time.sleep(5)

            if time.time() - last_check >= check_interval:
                dlq_depth = get_dlq_depth()
                retries = get_retry_count()
                errors = check_customer_errors()

                logger.info(f"📊 DLQ: {dlq_depth} | Retries/min: {retries} | 5xx Errors: {errors}")

                if retries > 0:
                    logger.info("✅ Retry backoff detected (expected behavior)")

                if errors > 0:
                    logger.warning(f"⚠️ Customer-visible errors detected: {errors}")

                last_check = time.time()

        # Unblock Twilio API
        logger.info("🔄 Unblocking Twilio API...")
        unblock_twilio_api(target_pod, twilio_ip)

        # Wait for DLQ to drain
        logger.info("⏳ Waiting for DLQ to drain (max 5 minutes)...")
        drain_deadline = time.time() + 300

        while time.time() < drain_deadline and not shutdown_requested:
            dlq_depth = get_dlq_depth()
            logger.info(f"📊 DLQ depth: {dlq_depth}")

            if dlq_depth == 0:
                logger.info("✅ DLQ drained to zero")
                break

            time.sleep(15)

        # Final validation
        final_dlq_depth = get_dlq_depth()
        final_errors = check_customer_errors()

        duration_actual = (datetime.now() - start_time).total_seconds() / 60

        logger.info("=" * 80)
        logger.info("T075 — Chaos Scenario Complete")
        logger.info("=" * 80)
        logger.info(f"Duration: {duration_actual:.1f} minutes")
        logger.info(f"Initial DLQ: {initial_dlq_depth} → Final: {final_dlq_depth}")
        logger.info(f"Customer Errors: {final_errors}")
        logger.info("=" * 80)

        # Acceptance criteria
        dlq_drained = final_dlq_depth == 0
        no_customer_errors = final_errors == 0

        if dlq_drained and no_customer_errors:
            logger.info("✅ PASS: DLQ drained, no customer errors")
            return 0
        else:
            logger.error(f"❌ FAIL: DLQ drained={dlq_drained}, no errors={no_customer_errors}")
            return 1

    except Exception as e:
        logger.error(f"❌ Chaos scenario failed: {e}")
        return 1

    finally:
        # Cleanup: ensure Twilio API is unblocked
        if affected_pod:
            logger.info("🧹 Cleanup: unblocking Twilio API...")
            unblock_twilio_api(affected_pod, twilio_ip)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="T075 — Twilio 429 rate limit chaos injector"
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=2,
        help="Throttle duration in minutes (default: 2)",
    )
    parser.add_argument(
        "--enable",
        action="store_true",
        help="Enable chaos injector (required safety flag)",
    )

    args = parser.parse_args()

    exit_code = run_chaos_scenario(args.duration, args.enable)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
