/**
 * T069 — Spike Load Test
 *
 * Simulates sudden traffic spike: 0 → 3000 messages/minute in 10 seconds,
 * hold for 2 minutes, then ramp down. Tests HPA autoscaling and burst handling.
 *
 * Purpose:
 *   - Verify HPA scales pods within 2 minutes
 *   - Validate system handles sudden traffic bursts without crashes
 *   - Confirm p99 latency stays under 8 seconds during spike
 *   - Test queue backpressure and recovery
 *
 * Acceptance Criteria (from tasks.md T069):
 *   - HPA scales within 2 minutes (verify via kubectl or Grafana)
 *   - p99 response time < 8s during spike
 *   - No pod crashes or OOM kills
 *
 * Usage:
 *   k6 run --out json=tests/load/results/spike-$(date +%Y%m%d-%H%M%S).json \
 *          tests/load/k6/spike.js
 *
 * Environment Variables:
 *   BASE_URL              Target base URL (default: http://localhost:3000)
 *   SPIKE_RATE            Peak messages per minute (default: 3000)
 *   RAMP_UP_DURATION      Time to reach peak (default: 10s)
 *   HOLD_DURATION         Time at peak (default: 2m)
 *   RAMP_DOWN_DURATION    Time to return to zero (default: 10s)
 *   WEB_FORM_RATIO        Web form percentage (default: 0.33)
 *   GMAIL_RATIO           Gmail percentage (default: 0.33)
 *   WHATSAPP_RATIO        WhatsApp percentage (default: 0.34)
 *   API_TOKEN             Bearer token for internal APIs
 */

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend, Counter } from 'k6/metrics';
import { randomString, randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js';

// ============================================================================
// Configuration
// ============================================================================

const BASE_URL = __ENV.BASE_URL || 'http://localhost:3000';
const SPIKE_RATE = parseInt(__ENV.SPIKE_RATE || '3000', 10); // msg/min at peak
const RAMP_UP_DURATION = __ENV.RAMP_UP_DURATION || '10s';
const HOLD_DURATION = __ENV.HOLD_DURATION || '2m';
const RAMP_DOWN_DURATION = __ENV.RAMP_DOWN_DURATION || '10s';
const WEB_FORM_RATIO = parseFloat(__ENV.WEB_FORM_RATIO || '0.33');
const GMAIL_RATIO = parseFloat(__ENV.GMAIL_RATIO || '0.33');
const WHATSAPP_RATIO = parseFloat(__ENV.WHATSAPP_RATIO || '0.34');
const API_TOKEN = __ENV.API_TOKEN || '';

const SPIKE_RATE_PER_SECOND = SPIKE_RATE / 60;

export const options = {
  scenarios: {
    spike_load: {
      executor: 'ramping-arrival-rate',
      startRate: 0,
      timeUnit: '1s',
      preAllocatedVUs: 100,
      maxVUs: 500,
      stages: [
        { duration: RAMP_UP_DURATION, target: SPIKE_RATE_PER_SECOND },   // Ramp up to spike
        { duration: HOLD_DURATION, target: SPIKE_RATE_PER_SECOND },      // Hold at peak
        { duration: RAMP_DOWN_DURATION, target: 0 },                     // Ramp down
      ],
    },
  },
  thresholds: {
    http_req_duration: ['p(99)<8000'], // T069 acceptance: p99 < 8s during spike
    http_req_failed: ['rate<0.05'],    // Allow 5% error rate during spike
    pod_crashes: ['count<1'],          // Zero pod crashes
  },
};

// ============================================================================
// Custom Metrics
// ============================================================================

const podCrashes = new Counter('pod_crashes');
const spikeLatency = new Trend('spike_latency');
const messagesSubmitted = new Counter('messages_submitted');
const messagesSucceeded = new Counter('messages_succeeded');
const messagesFailed = new Counter('messages_failed');

// ============================================================================
// Helper Functions (reused from sustained.js)
// ============================================================================

function generateEmail() {
  return `spike-test-${randomString(8)}@k6.test`;
}

function generatePhone() {
  return `+1555${randomIntBetween(1000000, 9999999)}`;
}

function generateMessage(channel) {
  return `T069 spike test - ${channel} - ${randomString(12)}`;
}

function submitWebForm() {
  const email = generateEmail();
  const message = generateMessage('webform');

  const payload = JSON.stringify({
    name: 'K6 Spike Test',
    contact_method: 'email',
    contact_value: email,
    category: 'technical',
    message: message,
  });

  const params = {
    headers: {
      'Content-Type': 'application/json',
      'x-correlation-id': randomString(36),
    },
    tags: { channel: 'webform' },
  };

  const startTime = Date.now();
  const response = http.post(`${BASE_URL}/api/webform`, payload, params);
  const duration = Date.now() - startTime;

  const success = check(response, {
    'webform: status 202': (r) => r.status === 202,
  });

  spikeLatency.add(duration);
  messagesSubmitted.add(1);

  if (success) {
    messagesSucceeded.add(1);
  } else {
    messagesFailed.add(1);
    // Check for pod crash indicators (503, connection refused)
    if (response.status === 503 || response.status === 0) {
      podCrashes.add(1);
    }
  }

  return success;
}

function submitGmail() {
  const email = generateEmail();
  const subject = `T069 Spike ${randomString(8)}`;
  const body = generateMessage('gmail');

  const payload = JSON.stringify({
    from: email,
    subject: subject,
    body: body,
  });

  const params = {
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${API_TOKEN}`,
    },
    tags: { channel: 'gmail' },
  };

  const startTime = Date.now();
  const response = http.post(`${BASE_URL}/api/internal/gmail/inject`, payload, params);
  const duration = Date.now() - startTime;

  const success = check(response, {
    'gmail: status 202': (r) => r.status === 202,
  });

  spikeLatency.add(duration);
  messagesSubmitted.add(1);

  if (success) {
    messagesSucceeded.add(1);
  } else {
    messagesFailed.add(1);
    if (response.status === 503 || response.status === 0) {
      podCrashes.add(1);
    }
  }

  return success;
}

function submitWhatsApp() {
  const phone = generatePhone();
  const message = generateMessage('whatsapp');

  const payload = JSON.stringify({
    from: phone,
    to: 'whatsapp:+14155238886',
    body: message,
  });

  const params = {
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${API_TOKEN}`,
    },
    tags: { channel: 'whatsapp' },
  };

  const startTime = Date.now();
  const response = http.post(`${BASE_URL}/api/internal/whatsapp/inject`, payload, params);
  const duration = Date.now() - startTime;

  const success = check(response, {
    'whatsapp: status 202': (r) => r.status === 202,
  });

  spikeLatency.add(duration);
  messagesSubmitted.add(1);

  if (success) {
    messagesSucceeded.add(1);
  } else {
    messagesFailed.add(1);
    if (response.status === 503 || response.status === 0) {
      podCrashes.add(1);
    }
  }

  return success;
}

// ============================================================================
// Main Test Function
// ============================================================================

export default function () {
  const rand = Math.random();

  if (rand < WEB_FORM_RATIO) {
    submitWebForm();
  } else if (rand < WEB_FORM_RATIO + GMAIL_RATIO) {
    submitGmail();
  } else {
    submitWhatsApp();
  }

  sleep(randomIntBetween(1, 3) / 10);
}

// ============================================================================
// Lifecycle Hooks
// ============================================================================

export function setup() {
  console.log('='.repeat(80));
  console.log('T069 — Spike Load Test');
  console.log('='.repeat(80));
  console.log(`Target: ${BASE_URL}`);
  console.log(`Spike Rate: ${SPIKE_RATE} msg/min (${SPIKE_RATE_PER_SECOND.toFixed(2)} msg/s)`);
  console.log(`Ramp Up: ${RAMP_UP_DURATION} | Hold: ${HOLD_DURATION} | Ramp Down: ${RAMP_DOWN_DURATION}`);
  console.log(`Channel Mix: Web ${(WEB_FORM_RATIO * 100).toFixed(0)}% | Gmail ${(GMAIL_RATIO * 100).toFixed(0)}% | WhatsApp ${(WHATSAPP_RATIO * 100).toFixed(0)}%`);
  console.log('='.repeat(80));
  console.log('⚠️  Monitor HPA scaling: kubectl get hpa -n crm-staging -w');
  console.log('⚠️  Monitor pod count: kubectl get pods -n crm-staging -l app=api -w');
  console.log('='.repeat(80));

  const warmup = http.get(`${BASE_URL}/healthz`);
  if (warmup.status !== 200) {
    throw new Error(`Warmup failed: ${BASE_URL}/healthz returned ${warmup.status}`);
  }

  return { startTime: Date.now() };
}

export function teardown(data) {
  const durationMs = Date.now() - data.startTime;
  const durationSec = (durationMs / 1000).toFixed(2);

  console.log('='.repeat(80));
  console.log('T069 — Spike Test Complete');
  console.log('='.repeat(80));
  console.log(`Actual Duration: ${durationSec} seconds`);
  console.log(`Messages Submitted: ${messagesSubmitted.value}`);
  console.log(`Messages Succeeded: ${messagesSucceeded.value}`);
  console.log(`Messages Failed: ${messagesFailed.value}`);
  console.log(`Pod Crashes Detected: ${podCrashes.value}`);
  console.log('='.repeat(80));
  console.log('Verify HPA scaling:');
  console.log('  kubectl describe hpa -n crm-staging');
  console.log('  kubectl top pods -n crm-staging');
  console.log('='.repeat(80));
}
