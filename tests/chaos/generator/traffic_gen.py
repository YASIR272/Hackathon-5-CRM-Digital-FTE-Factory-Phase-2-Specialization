"""
T077 — Synthetic Traffic Generator

This is an **operator-gated** traffic generator that produces realistic multi-channel
customer interactions for chaos testing scenarios. It simulates production traffic
patterns with configurable rate profiles, channel mix, and multi-channel customers.

Purpose:
    - Generate realistic traffic for chaos testing (1h, 4h, 8h, 24h runs)
    - Support configurable rate profiles (baseline, spikes, soak)
    - Simulate multi-channel customers (same email/phone across channels)
    - Maintain stable rate without self-drift over long runs

Acceptance Criteria (from tasks.md T077):
    - Generator can sustain 1000 msg/min against staging for 1 hour
    - No self-drift (rate remains stable throughout run)
    - Multi-channel customers correctly attributed
    - Realistic channel mix and message patterns

Usage:
    # Basic usage (100 msg/min baseline for 1 hour)
    python tests/chaos/generator/traffic_gen.py --enable --duration 60 --rate 100

    # With spike profile (baseline + periodic spikes)
    python tests/chaos/generator/traffic_gen.py --enable --duration 60 --rate 100 --spike-rate 500 --spike-interval 10

    # 24-hour gate profile
    python tests/chaos/generator/traffic_gen.py --enable --duration 1440 --rate 100 --spike-rate 500 --spike-interval 120

Environment Variables:
    BASE_URL                Target base URL (default: http://localhost:3000)
    API_TOKEN               Bearer token for internal APIs
    GMAIL_PROBE_API         Gmail injection endpoint
    GMAIL_PROBE_TOKEN       Gmail probe token
    WHATSAPP_PROBE_API      WhatsApp injection endpoint
    WHATSAPP_PROBE_TOKEN    WhatsApp probe token
    CHANNEL_MIX             Channel distribution (default: 40,35,25 for webform,gmail,whatsapp)
    MULTI_CHANNEL_RATIO     Percentage of multi-channel customers (default: 0.20)

Safety:
    - Operator must explicitly enable via --enable flag
    - Rate limiting to prevent accidental overload
    - Graceful shutdown via SIGINT (Ctrl+C)
    - Comprehensive logging and metrics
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
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_URL = os.getenv("BASE_URL", "http://localhost:3000")
API_TOKEN = os.getenv("API_TOKEN", "")
GMAIL_PROBE_API = os.getenv("GMAIL_PROBE_API", "")
GMAIL_PROBE_TOKEN = os.getenv("GMAIL_PROBE_TOKEN", "")
WHATSAPP_PROBE_API = os.getenv("WHATSAPP_PROBE_API", "")
WHATSAPP_PROBE_TOKEN = os.getenv("WHATSAPP_PROBE_TOKEN", "")

# Channel mix: webform, gmail, whatsapp (percentages)
CHANNEL_MIX_STR = os.getenv("CHANNEL_MIX", "40,35,25")
CHANNEL_MIX = [float(x) / 100 for x in CHANNEL_MIX_STR.split(",")]

# Multi-channel customer ratio
MULTI_CHANNEL_RATIO = float(os.getenv("MULTI_CHANNEL_RATIO", "0.20"))

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("traffic-generator.log"),
    ],
)
logger = logging.getLogger(__name__)

# Global state
shutdown_requested = False
stats = {
    "total_sent": 0,
    "webform_sent": 0,
    "gmail_sent": 0,
    "whatsapp_sent": 0,
    "multi_channel_customers": 0,
    "errors": 0,
}


def signal_handler(signum, frame):
    """Handle SIGINT (Ctrl+C) for graceful shutdown."""
    global shutdown_requested
    logger.warning("🛑 SIGINT received — stopping traffic generator gracefully")
    shutdown_requested = True


signal.signal(signal.SIGINT, signal_handler)


# ---------------------------------------------------------------------------
# Customer Pool Management
# ---------------------------------------------------------------------------

class CustomerPool:
    """Manages synthetic customer identities for realistic traffic patterns."""

    def __init__(self, multi_channel_ratio: float = 0.20):
        self.multi_channel_ratio = multi_channel_ratio
        self.customers: List[Dict[str, str]] = []
        self.multi_channel_customers: List[Dict[str, str]] = []

    def get_or_create_customer(self, force_multi_channel: bool = False) -> Dict[str, str]:
        """Get existing customer or create new one."""
        # Decide if this should be a multi-channel customer
        is_multi_channel = force_multi_channel or random.random() < self.multi_channel_ratio

        if is_multi_channel and self.multi_channel_customers:
            # Reuse existing multi-channel customer
            return random.choice(self.multi_channel_customers)

        # Create new customer
        run_id = uuid.uuid4().hex[:8]
        customer = {
            "email": f"traffic-gen-{run_id}@test.example.com",
            "phone": f"+1555{random.randint(1000000, 9999999)}",
            "name": f"Test Customer {run_id[:4]}",
        }

        if is_multi_channel:
            self.multi_channel_customers.append(customer)
            stats["multi_channel_customers"] += 1

        self.customers.append(customer)
        return customer


# ---------------------------------------------------------------------------
# Channel Submission Functions
# ---------------------------------------------------------------------------

def submit_webform(customer: Dict[str, str], message: str) -> bool:
    """Submit via web form endpoint."""
    try:
        import requests

        payload = {
            "name": customer["name"],
            "contact_method": "email",
            "contact_value": customer["email"],
            "category": random.choice(["technical", "billing", "general"]),
            "message": message,
        }

        headers = {
            "Content-Type": "application/json",
            "x-correlation-id": str(uuid.uuid4()),
        }

        resp = requests.post(
            f"{BASE_URL}/api/webform",
            json=payload,
            headers=headers,
            timeout=10,
        )

        if resp.status_code == 202:
            stats["webform_sent"] += 1
            return True
        else:
            logger.warning(f"Webform submission failed: {resp.status_code}")
            stats["errors"] += 1
            return False

    except Exception as e:
        logger.error(f"Webform submission error: {e}")
        stats["errors"] += 1
        return False


def submit_gmail(customer: Dict[str, str], message: str) -> bool:
    """Submit via Gmail probe API."""
    if not GMAIL_PROBE_API:
        logger.warning("GMAIL_PROBE_API not set — skipping Gmail submission")
        return False

    try:
        import requests

        payload = {
            "from": customer["email"],
            "subject": f"Traffic Gen: {message[:50]}",
            "body": message,
        }

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GMAIL_PROBE_TOKEN}",
        }

        resp = requests.post(
            f"{GMAIL_PROBE_API}/gmail/inject",
            json=payload,
            headers=headers,
            timeout=10,
        )

        if resp.status_code == 202:
            stats["gmail_sent"] += 1
            return True
        else:
            logger.warning(f"Gmail submission failed: {resp.status_code}")
            stats["errors"] += 1
            return False

    except Exception as e:
        logger.error(f"Gmail submission error: {e}")
        stats["errors"] += 1
        return False


def submit_whatsapp(customer: Dict[str, str], message: str) -> bool:
    """Submit via WhatsApp probe API."""
    if not WHATSAPP_PROBE_API:
        logger.warning("WHATSAPP_PROBE_API not set — skipping WhatsApp submission")
        return False

    try:
        import requests

        payload = {
            "from": customer["phone"],
            "to": "whatsapp:+14155238886",  # Twilio sandbox
            "body": message,
        }

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {WHATSAPP_PROBE_TOKEN}",
        }

        resp = requests.post(
            f"{WHATSAPP_PROBE_API}/whatsapp/inject",
            json=payload,
            headers=headers,
            timeout=10,
        )

        if resp.status_code == 202:
            stats["whatsapp_sent"] += 1
            return True
        else:
            logger.warning(f"WhatsApp submission failed: {resp.status_code}")
            stats["errors"] += 1
            return False

    except Exception as e:
        logger.error(f"WhatsApp submission error: {e}")
        stats["errors"] += 1
        return False


# ---------------------------------------------------------------------------
# Message Generation
# ---------------------------------------------------------------------------

MESSAGE_TEMPLATES = [
    "I need help with my account billing. Can you assist?",
    "Technical issue: unable to access dashboard. Please help.",
    "Question about pricing plans and features.",
    "Request for account upgrade to premium tier.",
    "Bug report: error message when trying to save settings.",
    "How do I reset my password? Forgot login credentials.",
    "Inquiry about API rate limits and documentation.",
    "Feature request: add export functionality to reports.",
    "Support needed for integration with third-party service.",
    "General question about service availability and uptime.",
]


def generate_message() -> str:
    """Generate realistic customer message."""
    template = random.choice(MESSAGE_TEMPLATES)
    timestamp = datetime.now().isoformat()
    return f"{template} [Traffic Gen {timestamp}]"


# ---------------------------------------------------------------------------
# Traffic Generation Loop
# ---------------------------------------------------------------------------

def run_traffic_generator(
    duration_minutes: int,
    baseline_rate: int,
    spike_rate: Optional[int],
    spike_interval: Optional[int],
    enable: bool,
):
    """Execute synthetic traffic generation."""
    if not enable:
        logger.error("❌ Traffic generator not enabled. Use --enable flag to proceed.")
        logger.error("   This is a safety check to prevent accidental execution.")
        sys.exit(1)

    logger.info("=" * 80)
    logger.info("T077 — Synthetic Traffic Generator")
    logger.info("=" * 80)
    logger.info(f"Target: {BASE_URL}")
    logger.info(f"Duration: {duration_minutes} minutes")
    logger.info(f"Baseline Rate: {baseline_rate} msg/min")
    if spike_rate and spike_interval:
        logger.info(f"Spike Rate: {spike_rate} msg/min every {spike_interval} minutes")
    logger.info(f"Channel Mix: Webform {CHANNEL_MIX[0]*100:.0f}% | Gmail {CHANNEL_MIX[1]*100:.0f}% | WhatsApp {CHANNEL_MIX[2]*100:.0f}%")
    logger.info(f"Multi-channel Customers: {MULTI_CHANNEL_RATIO*100:.0f}%")
    logger.info("=" * 80)
    logger.info("Press Ctrl+C to stop gracefully")
    logger.info("=" * 80)

    # Initialize customer pool
    customer_pool = CustomerPool(multi_channel_ratio=MULTI_CHANNEL_RATIO)

    start_time = datetime.now()
    end_time = start_time + timedelta(minutes=duration_minutes)
    last_spike = start_time

    logger.info(f"🚀 Starting traffic generation at {start_time.isoformat()}")

    while datetime.now() < end_time and not shutdown_requested:
        # Determine current rate (baseline or spike)
        current_rate = baseline_rate
        if spike_rate and spike_interval:
            time_since_spike = (datetime.now() - last_spike).total_seconds() / 60
            if time_since_spike >= spike_interval:
                current_rate = spike_rate
                last_spike = datetime.now()
                logger.info(f"📈 SPIKE: Increasing rate to {spike_rate} msg/min for 2 minutes")

        # Calculate messages to send this minute
        messages_per_minute = current_rate
        interval_seconds = 60.0 / messages_per_minute

        # Send messages for this minute
        minute_start = time.time()
        messages_sent_this_minute = 0

        while time.time() - minute_start < 60 and not shutdown_requested:
            # Select channel based on mix
            rand = random.random()
            if rand < CHANNEL_MIX[0]:
                channel = "webform"
            elif rand < CHANNEL_MIX[0] + CHANNEL_MIX[1]:
                channel = "gmail"
            else:
                channel = "whatsapp"

            # Get customer and generate message
            customer = customer_pool.get_or_create_customer()
            message = generate_message()

            # Submit to selected channel
            if channel == "webform":
                submit_webform(customer, message)
            elif channel == "gmail":
                submit_gmail(customer, message)
            elif channel == "whatsapp":
                submit_whatsapp(customer, message)

            stats["total_sent"] += 1
            messages_sent_this_minute += 1

            # Sleep to maintain rate
            time.sleep(interval_seconds)

        # Log progress every minute
        elapsed_minutes = (datetime.now() - start_time).total_seconds() / 60
        logger.info(
            f"📊 T+{elapsed_minutes:.1f}m: Sent {messages_sent_this_minute} msg "
            f"(Total: {stats['total_sent']}, Errors: {stats['errors']})"
        )

    # Final report
    duration_actual = (datetime.now() - start_time).total_seconds() / 60
    actual_rate = stats["total_sent"] / duration_actual if duration_actual > 0 else 0

    logger.info("=" * 80)
    logger.info("T077 — Traffic Generation Complete")
    logger.info("=" * 80)
    logger.info(f"Duration: {duration_actual:.1f} minutes")
    logger.info(f"Total Messages: {stats['total_sent']}")
    logger.info(f"  Webform: {stats['webform_sent']}")
    logger.info(f"  Gmail: {stats['gmail_sent']}")
    logger.info(f"  WhatsApp: {stats['whatsapp_sent']}")
    logger.info(f"Multi-channel Customers: {stats['multi_channel_customers']}")
    logger.info(f"Errors: {stats['errors']}")
    logger.info(f"Actual Rate: {actual_rate:.1f} msg/min")
    logger.info(f"Target Rate: {baseline_rate} msg/min")
    logger.info(f"Drift: {abs(actual_rate - baseline_rate):.1f} msg/min ({abs(actual_rate - baseline_rate) / baseline_rate * 100:.1f}%)")
    logger.info("=" * 80)

    # Acceptance criteria: < 5% drift
    drift_percent = abs(actual_rate - baseline_rate) / baseline_rate * 100
    if drift_percent < 5:
        logger.info("✅ PASS: Rate stable with < 5% drift")
        return 0
    else:
        logger.error(f"❌ FAIL: Rate drift {drift_percent:.1f}% exceeds 5% threshold")
        return 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def load_profile(path: str) -> Dict[str, object]:
    """Load a declarative traffic profile (e.g. profiles/24h.yaml).

    Returns a dict of generator defaults. Channel mix and multi-channel ratio
    are applied to the module-level CHANNEL_MIX / MULTI_CHANNEL_RATIO globals so
    the existing submission functions pick them up unchanged. Explicit CLI flags
    still win over profile values (see main()).
    """
    global CHANNEL_MIX, MULTI_CHANNEL_RATIO

    import yaml  # local import: only needed when --profile is used

    with open(path, "r", encoding="utf-8") as fh:
        doc = yaml.safe_load(fh) or {}

    mix = doc.get("channel_mix")
    if isinstance(mix, dict):
        CHANNEL_MIX = [
            float(mix.get("webform", 40)) / 100,
            float(mix.get("gmail", 35)) / 100,
            float(mix.get("whatsapp", 25)) / 100,
        ]
    if doc.get("multi_channel_ratio") is not None:
        MULTI_CHANNEL_RATIO = float(doc["multi_channel_ratio"])

    return {
        "duration": doc.get("duration_minutes"),
        "rate": doc.get("baseline_rate"),
        "spike_rate": doc.get("spike_rate"),
        "spike_interval": doc.get("spike_interval_minutes"),
        "name": doc.get("name", "unnamed-profile"),
    }


def main():
    parser = argparse.ArgumentParser(
        description="T077 — Synthetic traffic generator for chaos testing"
    )
    parser.add_argument(
        "--profile",
        help="Load a declarative traffic profile YAML (e.g. tests/chaos/generator/profiles/24h.yaml). "
             "Explicit flags below override profile values.",
    )
    # Defaults are None so we can tell whether the operator set a flag explicitly
    # (and should override the profile) vs. left it at the default.
    parser.add_argument(
        "--duration",
        type=int,
        default=None,
        help="Test duration in minutes (default: 60, or profile value)",
    )
    parser.add_argument(
        "--rate",
        type=int,
        default=None,
        help="Baseline message rate per minute (default: 100, or profile value)",
    )
    parser.add_argument(
        "--spike-rate",
        type=int,
        help="Spike message rate per minute (optional)",
    )
    parser.add_argument(
        "--spike-interval",
        type=int,
        help="Minutes between spikes (optional)",
    )
    parser.add_argument(
        "--enable",
        action="store_true",
        help="Enable traffic generator (required safety flag)",
    )

    args = parser.parse_args()

    # Profile supplies defaults; explicit CLI flags take precedence.
    profile: Dict[str, object] = {}
    if args.profile:
        profile = load_profile(args.profile)
        logger.info(f"Loaded traffic profile '{profile.get('name')}' from {args.profile}")

    duration = args.duration if args.duration is not None else profile.get("duration") or 60
    rate = args.rate if args.rate is not None else profile.get("rate") or 100
    spike_rate = args.spike_rate if args.spike_rate is not None else profile.get("spike_rate")
    spike_interval = args.spike_interval if args.spike_interval is not None else profile.get("spike_interval")

    exit_code = run_traffic_generator(
        int(duration),
        int(rate),
        int(spike_rate) if spike_rate is not None else None,
        int(spike_interval) if spike_interval is not None else None,
        args.enable,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
