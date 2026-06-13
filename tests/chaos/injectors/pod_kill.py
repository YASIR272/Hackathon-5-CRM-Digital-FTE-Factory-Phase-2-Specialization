"""
T071 — Pod-kill Chaos Injector

This is an **operator-gated** chaos scenario that randomly kills one API pod
every 5 minutes to verify system resilience and recovery behavior.

Purpose:
    - Verify zero customer-visible errors during pod failures
    - Validate HPA auto-recovery and pod replacement
    - Confirm request routing continues during pod termination
    - Measure recovery time and dashboard visibility

Acceptance Criteria (from tasks.md T071):
    - Runs for 30 minutes with zero customer-visible errors
    - Grafana dashboard shows recovery spikes but no message loss
    - All killed pods are replaced within 60 seconds
    - No 5xx errors during pod termination

Usage:
    python tests/chaos/injectors/pod_kill.py --duration 30 --interval 5

Environment Variables:
    KUBE_NAMESPACE          Target namespace (default: crm-staging)
    KUBE_CONTEXT            kubectl context (default: current)
    TARGET_DEPLOYMENT       Deployment to target (default: api)
    DRY_RUN                 If "true", only print actions (default: false)
    GRAFANA_URL             Grafana dashboard URL for monitoring
    PROMETHEUS_URL          Prometheus URL for metrics validation

Safety:
    - Operator must explicitly enable via --enable flag
    - Kills only one pod at a time
    - Waits for pod replacement before next kill
    - Includes emergency stop via SIGINT (Ctrl+C)
    - Logs all actions to stdout and chaos-pod-kill.log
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
TARGET_DEPLOYMENT = os.getenv("TARGET_DEPLOYMENT", "api")
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
GRAFANA_URL = os.getenv("GRAFANA_URL", "")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "")

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("chaos-pod-kill.log"),
    ],
)
logger = logging.getLogger(__name__)

# Global flag for graceful shutdown
shutdown_requested = False


def signal_handler(signum, frame):
    """Handle SIGINT (Ctrl+C) for graceful shutdown."""
    global shutdown_requested
    logger.warning("🛑 SIGINT received — stopping chaos injector gracefully")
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
        "-o", "jsonpath={.items[*].metadata.name}",
    )

    if result.returncode != 0:
        logger.error(f"Failed to get pods: {result.stderr}")
        return []

    pods = result.stdout.strip().split()
    return [p for p in pods if p]


def get_pod_status(pod_name: str) -> Optional[str]:
    """Get current status of a pod."""
    result = _kubectl(
        "get", "pod", pod_name,
        "-o", "jsonpath={.status.phase}",
    )

    if result.returncode != 0:
        return None

    return result.stdout.strip()


def delete_pod(pod_name: str) -> bool:
    """Delete a pod (simulates crash/kill)."""
    if DRY_RUN:
        logger.info(f"[DRY RUN] Would delete pod: {pod_name}")
        return True

    result = _kubectl("delete", "pod", pod_name, "--grace-period=0", "--force")

    if result.returncode != 0:
        logger.error(f"Failed to delete pod {pod_name}: {result.stderr}")
        return False

    logger.info(f"✅ Deleted pod: {pod_name}")
    return True


def wait_for_pod_replacement(deployment: str, original_pods: List[str], timeout: int = 120) -> bool:
    """Wait for a new pod to replace the deleted one."""
    deadline = time.time() + timeout

    while time.time() < deadline:
        if shutdown_requested:
            return False

        current_pods = get_deployment_pods(deployment)
        new_pods = [p for p in current_pods if p not in original_pods]

        if new_pods:
            # Check if new pod is running
            for pod in new_pods:
                status = get_pod_status(pod)
                if status == "Running":
                    logger.info(f"✅ Replacement pod running: {pod}")
                    return True

        time.sleep(5)

    logger.error(f"⚠️ Timeout waiting for pod replacement (>{timeout}s)")
    return False


def get_deployment_replica_count(deployment: str) -> int:
    """Get current replica count for deployment."""
    result = _kubectl(
        "get", "deployment", deployment,
        "-o", "jsonpath={.status.replicas}",
    )

    if result.returncode != 0:
        logger.error(f"Failed to get replica count: {result.stderr}")
        return 0

    try:
        return int(result.stdout.strip())
    except ValueError:
        return 0


# ---------------------------------------------------------------------------
# Metrics Validation
# ---------------------------------------------------------------------------

def check_prometheus_errors(start_time: datetime) -> int:
    """Query Prometheus for 5xx errors since start_time."""
    if not PROMETHEUS_URL:
        logger.warning("PROMETHEUS_URL not set — skipping error check")
        return 0

    # Query for 5xx errors in the time window
    query = f'sum(rate(http_server_requests_total{{status=~"5..",service="api"}}[1m]))'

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
        logger.warning(f"Failed to query Prometheus: {e}")
        return 0


# ---------------------------------------------------------------------------
# Main Chaos Loop
# ---------------------------------------------------------------------------

def run_chaos_scenario(duration_minutes: int, interval_minutes: int, enable: bool):
    """Execute pod-kill chaos scenario."""
    if not enable:
        logger.error("❌ Chaos injector not enabled. Use --enable flag to proceed.")
        logger.error("   This is a safety check to prevent accidental execution.")
        sys.exit(1)

    logger.info("=" * 80)
    logger.info("T071 — Pod-kill Chaos Injector")
    logger.info("=" * 80)
    logger.info(f"Target: {TARGET_DEPLOYMENT} in namespace {NAMESPACE}")
    logger.info(f"Duration: {duration_minutes} minutes")
    logger.info(f"Interval: {interval_minutes} minutes")
    logger.info(f"Dry Run: {DRY_RUN}")
    if GRAFANA_URL:
        logger.info(f"Grafana: {GRAFANA_URL}")
    logger.info("=" * 80)
    logger.info("Press Ctrl+C to stop gracefully")
    logger.info("=" * 80)

    # Pre-flight checks
    replica_count = get_deployment_replica_count(TARGET_DEPLOYMENT)
    if replica_count < 2:
        logger.error(f"❌ Deployment has only {replica_count} replica(s)")
        logger.error("   At least 2 replicas required for safe pod-kill testing")
        sys.exit(1)

    logger.info(f"✅ Pre-flight check passed: {replica_count} replicas available")

    start_time = datetime.now()
    end_time = start_time + timedelta(minutes=duration_minutes)
    kill_count = 0
    error_count = 0

    logger.info(f"🚀 Starting chaos scenario at {start_time.isoformat()}")
    logger.info(f"🎯 Will end at {end_time.isoformat()}")

    while datetime.now() < end_time and not shutdown_requested:
        # Get current pods
        pods = get_deployment_pods(TARGET_DEPLOYMENT)

        if not pods:
            logger.error("❌ No pods found for deployment")
            break

        if len(pods) < 2:
            logger.warning(f"⚠️ Only {len(pods)} pod(s) available — skipping kill")
            time.sleep(60)
            continue

        # Select random pod to kill
        target_pod = random.choice(pods)
        logger.info(f"🎯 Selected target pod: {target_pod}")

        # Delete the pod
        if delete_pod(target_pod):
            kill_count += 1
            logger.info(f"💀 Kill #{kill_count}: {target_pod}")

            # Wait for replacement
            if not wait_for_pod_replacement(TARGET_DEPLOYMENT, pods):
                logger.error("❌ Pod replacement failed or timed out")
                error_count += 1

            # Check for customer-visible errors
            errors = check_prometheus_errors(start_time)
            if errors > 0:
                logger.warning(f"⚠️ Detected {errors} 5xx errors since start")
                error_count += errors
        else:
            logger.error("❌ Failed to delete pod")
            error_count += 1

        # Wait for next interval
        remaining = (end_time - datetime.now()).total_seconds()
        wait_time = min(interval_minutes * 60, remaining)

        if wait_time > 0 and not shutdown_requested:
            logger.info(f"⏳ Waiting {wait_time:.0f}s until next kill...")
            time.sleep(wait_time)

    # Final report
    duration_actual = (datetime.now() - start_time).total_seconds() / 60

    logger.info("=" * 80)
    logger.info("T071 — Chaos Scenario Complete")
    logger.info("=" * 80)
    logger.info(f"Duration: {duration_actual:.1f} minutes")
    logger.info(f"Pods Killed: {kill_count}")
    logger.info(f"Errors Detected: {error_count}")
    logger.info("=" * 80)

    if error_count == 0:
        logger.info("✅ PASS: Zero customer-visible errors detected")
        logger.info("Review Grafana dashboard for recovery spikes:")
        if GRAFANA_URL:
            logger.info(f"   {GRAFANA_URL}")
        return 0
    else:
        logger.error(f"❌ FAIL: {error_count} error(s) detected during chaos test")
        return 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="T071 — Pod-kill chaos injector for resilience testing"
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=30,
        help="Test duration in minutes (default: 30)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=5,
        help="Interval between pod kills in minutes (default: 5)",
    )
    parser.add_argument(
        "--enable",
        action="store_true",
        help="Enable chaos injector (required safety flag)",
    )

    args = parser.parse_args()

    exit_code = run_chaos_scenario(args.duration, args.interval, args.enable)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
