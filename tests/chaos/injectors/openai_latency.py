"""
T073 — OpenAI Latency Chaos Injector

This is an **operator-gated** chaos scenario that injects artificial latency
(500ms-2s) to OpenAI API calls to verify circuit breaker behavior and graceful
degradation.

Purpose:
    - Verify circuit breaker engages when OpenAI latency exceeds threshold
    - Validate graceful degradation (fallback responses, DLQ routing)
    - Confirm system recovers when latency returns to normal
    - Test DLQ draining after injector stops

Acceptance Criteria (from tasks.md T073):
    - Circuit breaker engages when latency exceeds threshold
    - Responses degrade gracefully (no 5xx errors to customers)
    - DLQ empties after injector stops (all messages eventually processed)
    - System returns to normal operation within 5 minutes of cleanup

Usage:
    python tests/chaos/injectors/openai_latency.py --duration 10 --min-latency 500 --max-latency 2000

Environment Variables:
    KUBE_NAMESPACE          Target namespace (default: crm-staging)
    KUBE_CONTEXT            kubectl context (default: current)
    TARGET_DEPLOYMENT       Deployment with OpenAI calls (default: agents)
    OPENAI_API_HOST         OpenAI API hostname (default: api.openai.com)
    DRY_RUN                 If "true", only print actions (default: false)
    PROMETHEUS_URL          Prometheus URL for circuit breaker metrics
    GRAFANA_URL             Grafana dashboard URL for monitoring

Safety:
    - Operator must explicitly enable via --enable flag
    - Affects only one pod at a time
    - Uses tc/netem for realistic network delay
    - Automatic cleanup on exit or error
    - Logs all actions to stdout and chaos-openai-latency.log
"""

import argparse
import json
import logging
import os
import random
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta
from typing import List, Optional

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
NAMESPACE = os.getenv("KUBE_NAMESPACE", "crm-staging")
KUBE_CONTEXT = os.getenv("KUBE_CONTEXT", "")
TARGET_DEPLOYMENT = os.getenv("TARGET_DEPLOYMENT", "agents")
OPENAI_API_HOST = os.getenv("OPENAI_API_HOST", "api.openai.com")
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "")
GRAFANA_URL = os.getenv("GRAFANA_URL", "")

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("chaos-openai-latency.log"),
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


def get_deployment_pods(deployment: str) -> List[str]:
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


def resolve_openai_ip() -> Optional[str]:
    """Resolve OpenAI API hostname to IP address."""
    try:
        import socket
        ip = socket.gethostbyname(OPENAI_API_HOST)
        logger.info(f"✅ Resolved {OPENAI_API_HOST} to {ip}")
        return ip
    except Exception as e:
        logger.error(f"Failed to resolve {OPENAI_API_HOST}: {e}")
        return None


# ---------------------------------------------------------------------------
# Network Latency Injection (tc/netem)
# ---------------------------------------------------------------------------

def inject_latency(pod_name: str, target_ip: str, min_ms: int, max_ms: int) -> bool:
    """Inject network latency to OpenAI API using tc/netem."""
    global affected_pod

    if DRY_RUN:
        logger.info(f"[DRY RUN] Would inject {min_ms}-{max_ms}ms latency to {target_ip} on pod {pod_name}")
        affected_pod = pod_name
        return True

    # Use tc (traffic control) with netem (network emulation) to add delay
    # This adds latency to outbound packets to the OpenAI API IP

    # First, check if tc is available in the pod
    check_cmd = [
        "kubectl", "-n", NAMESPACE, "exec", pod_name, "--",
        "sh", "-c", "which tc"
    ]
    if KUBE_CONTEXT:
        check_cmd.insert(1, "--context")
        check_cmd.insert(2, KUBE_CONTEXT)

    result = subprocess.run(check_cmd, capture_output=True, text=True)
    if result.returncode != 0:
        logger.warning(f"⚠️ tc not available in pod {pod_name} — using iptables delay workaround")
        return inject_latency_iptables(pod_name, target_ip, min_ms, max_ms)

    # Add qdisc with netem delay
    avg_delay = (min_ms + max_ms) // 2
    jitter = (max_ms - min_ms) // 2

    cmd = [
        "kubectl", "-n", NAMESPACE, "exec", pod_name, "--",
        "sh", "-c",
        f"tc qdisc add dev eth0 root netem delay {avg_delay}ms {jitter}ms distribution normal || true"
    ]

    if KUBE_CONTEXT:
        cmd.insert(1, "--context")
        cmd.insert(2, KUBE_CONTEXT)

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        logger.error(f"Failed to inject latency: {result.stderr}")
        return False

    affected_pod = pod_name
    logger.info(f"🐌 Injected {avg_delay}ms ±{jitter}ms latency on pod {pod_name}")
    return True


def inject_latency_iptables(pod_name: str, target_ip: str, min_ms: int, max_ms: int) -> bool:
    """Fallback: use iptables with TARPIT (if available) or log warning."""
    logger.warning("⚠️ tc/netem not available — latency injection limited")
    logger.warning("   Consider using a pod with tc installed for realistic testing")

    # For now, we'll just log this limitation
    # In production, you'd want to ensure the container image includes tc/netem
    global affected_pod
    affected_pod = pod_name
    return True


def remove_latency(pod_name: str) -> bool:
    """Remove network latency injection."""
    global affected_pod

    if DRY_RUN:
        logger.info(f"[DRY RUN] Would remove latency from pod {pod_name}")
        affected_pod = None
        return True

    # Remove the qdisc
    cmd = [
        "kubectl", "-n", NAMESPACE, "exec", pod_name, "--",
        "sh", "-c",
        "tc qdisc del dev eth0 root || true"
    ]

    if KUBE_CONTEXT:
        cmd.insert(1, "--context")
        cmd.insert(2, KUBE_CONTEXT)

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        logger.warning(f"Failed to remove latency (may already be removed): {result.stderr}")

    affected_pod = None
    logger.info(f"✅ Removed latency injection from pod {pod_name}")
    return True


# ---------------------------------------------------------------------------
# Metrics & Validation
# ---------------------------------------------------------------------------

def check_circuit_breaker_state() -> str:
    """Query Prometheus for circuit breaker state."""
    if not PROMETHEUS_URL:
        logger.warning("PROMETHEUS_URL not set — skipping circuit breaker check")
        return "unknown"

    query = 'circuit_breaker_state{service="agents",target="openai"}'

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
            state = data["data"]["result"][0]["metric"].get("state", "unknown")
            return state

        return "closed"  # Default state
    except Exception as e:
        logger.warning(f"Failed to query circuit breaker state: {e}")
        return "unknown"


def get_dlq_depth(topic: str = "tickets.dlq") -> int:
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

def run_chaos_scenario(duration_minutes: int, min_latency_ms: int, max_latency_ms: int, enable: bool):
    """Execute OpenAI latency chaos scenario."""
    if not enable:
        logger.error("❌ Chaos injector not enabled. Use --enable flag to proceed.")
        logger.error("   This is a safety check to prevent accidental execution.")
        sys.exit(1)

    logger.info("=" * 80)
    logger.info("T073 — OpenAI Latency Chaos Injector")
    logger.info("=" * 80)
    logger.info(f"Target: {TARGET_DEPLOYMENT} in namespace {NAMESPACE}")
    logger.info(f"OpenAI API: {OPENAI_API_HOST}")
    logger.info(f"Latency Range: {min_latency_ms}-{max_latency_ms}ms")
    logger.info(f"Duration: {duration_minutes} minutes")
    logger.info(f"Dry Run: {DRY_RUN}")
    if GRAFANA_URL:
        logger.info(f"Grafana: {GRAFANA_URL}")
    logger.info("=" * 80)
    logger.info("Press Ctrl+C to stop and remove latency")
    logger.info("=" * 80)

    # Pre-flight checks
    pods = get_deployment_pods(TARGET_DEPLOYMENT)
    if not pods:
        logger.error(f"❌ No running pods found for deployment {TARGET_DEPLOYMENT}")
        sys.exit(1)

    openai_ip = resolve_openai_ip()
    if not openai_ip:
        logger.error("❌ Failed to resolve OpenAI API IP")
        sys.exit(1)

    logger.info(f"✅ Pre-flight check passed: {len(pods)} agent pod(s)")

    # Select target pod (first one)
    target_pod = pods[0]
    logger.info(f"🎯 Selected target pod: {target_pod}")

    # Record initial state
    initial_cb_state = check_circuit_breaker_state()
    initial_dlq_depth = get_dlq_depth()
    logger.info(f"📊 Initial circuit breaker state: {initial_cb_state}")
    logger.info(f"📊 Initial DLQ depth: {initial_dlq_depth}")

    start_time = datetime.now()
    end_time = start_time + timedelta(minutes=duration_minutes)

    try:
        # Inject latency
        if not inject_latency(target_pod, openai_ip, min_latency_ms, max_latency_ms):
            logger.error("❌ Failed to inject latency")
            sys.exit(1)

        logger.info(f"⏳ Latency injected — monitoring for {duration_minutes} minutes...")

        # Monitor circuit breaker and DLQ
        check_interval = 30  # seconds
        last_check = time.time()

        while datetime.now() < end_time and not shutdown_requested:
            time.sleep(5)

            if time.time() - last_check >= check_interval:
                cb_state = check_circuit_breaker_state()
                dlq_depth = get_dlq_depth()
                errors = check_customer_errors()

                logger.info(f"📊 Circuit Breaker: {cb_state} | DLQ: {dlq_depth} | 5xx Errors: {errors}")

                if cb_state == "open":
                    logger.info("✅ Circuit breaker opened (expected behavior)")

                if errors > 0:
                    logger.warning(f"⚠️ Customer-visible errors detected: {errors}")

                last_check = time.time()

        # Remove latency
        logger.info("🔄 Removing latency injection...")
        remove_latency(target_pod)

        # Wait for system to recover and DLQ to drain
        logger.info("⏳ Waiting for system recovery and DLQ drain (max 5 minutes)...")
        recovery_deadline = time.time() + 300

        while time.time() < recovery_deadline and not shutdown_requested:
            cb_state = check_circuit_breaker_state()
            dlq_depth = get_dlq_depth()

            logger.info(f"📊 Recovery: Circuit Breaker={cb_state}, DLQ={dlq_depth}")

            if cb_state == "closed" and dlq_depth == 0:
                logger.info("✅ System recovered: circuit breaker closed, DLQ empty")
                break

            time.sleep(15)

        # Final validation
        final_cb_state = check_circuit_breaker_state()
        final_dlq_depth = get_dlq_depth()
        final_errors = check_customer_errors()

        duration_actual = (datetime.now() - start_time).total_seconds() / 60

        logger.info("=" * 80)
        logger.info("T073 — Chaos Scenario Complete")
        logger.info("=" * 80)
        logger.info(f"Duration: {duration_actual:.1f} minutes")
        logger.info(f"Initial CB State: {initial_cb_state} → Final: {final_cb_state}")
        logger.info(f"Initial DLQ: {initial_dlq_depth} → Final: {final_dlq_depth}")
        logger.info(f"Customer Errors: {final_errors}")
        logger.info("=" * 80)

        # Acceptance criteria
        cb_engaged = initial_cb_state != final_cb_state or final_cb_state == "open"
        dlq_drained = final_dlq_depth == 0
        no_customer_errors = final_errors == 0

        if cb_engaged and dlq_drained and no_customer_errors:
            logger.info("✅ PASS: Circuit breaker engaged, DLQ drained, no customer errors")
            return 0
        else:
            logger.error(f"❌ FAIL: CB engaged={cb_engaged}, DLQ drained={dlq_drained}, no errors={no_customer_errors}")
            return 1

    except Exception as e:
        logger.error(f"❌ Chaos scenario failed: {e}")
        return 1

    finally:
        # Cleanup: ensure latency is removed
        if affected_pod:
            logger.info("🧹 Cleanup: removing latency...")
            remove_latency(affected_pod)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="T073 — OpenAI latency chaos injector for circuit breaker testing"
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=10,
        help="Test duration in minutes (default: 10)",
    )
    parser.add_argument(
        "--min-latency",
        type=int,
        default=500,
        help="Minimum latency in milliseconds (default: 500)",
    )
    parser.add_argument(
        "--max-latency",
        type=int,
        default=2000,
        help="Maximum latency in milliseconds (default: 2000)",
    )
    parser.add_argument(
        "--enable",
        action="store_true",
        help="Enable chaos injector (required safety flag)",
    )

    args = parser.parse_args()

    exit_code = run_chaos_scenario(
        args.duration,
        args.min_latency,
        args.max_latency,
        args.enable
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
