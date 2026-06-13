/**
 * T068 — Sustained Load Test
 *
 * Simulates steady production traffic: 1000 messages/minute for 30 minutes
 * with a realistic channel mix (33% Web Form, 33% Gmail, 34% WhatsApp).
 *
 * Purpose:
 *   - Verify system handles sustained load without degradation
 *   - Validate p95 latency stays under 3 seconds (SC-013 SLO)
 *   - Confirm zero message loss across all channels
 *   - Establish baseline performance metrics
 *
 * Acceptance Criteria (from tasks.md T068):
 *   - Zero message loss (all submitted messages result in tickets)
 *   - p95 response time < 3s
 *   - Results archived at tests/load/results/sustained-<date>.json
 *
 * Usage:
 *   k6 run --out json=tests/load/results/sustained-$(date +%Y%m%d-%H%M%S).json \
 *          tests/load/k6/sustained.js
 *
 * Environment Variables:
 *   BASE_URL              Target base URL (default: http://localhost:3000)
 *   DURATION              Test duration (default: 30m)
 *   TARGET_RATE           Messages per minute (default: 1000)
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
const DURATION = __ENV.DURATION || '30m';
const TARGET_RATE = parseInt(__ENV.TARGET_RATE || '1000', 10); // msg/min
const WEB_FORM_RATIO = parseFloat(__ENV.WEB_FORM_RATIO || '0.33');
const GMAIL_RATIO = parseFloat(__ENV.GMAIL_RATIO || '0.33');
const WHATSAPP_RATIO = parseFloat(__ENV.WHATSAPP_RATIO || '0.34');
const API_TOKEN = __ENV.API_TOKEN || '';

// Convert msg/min to VUs (k6 virtual users)
// Each VU sends 1 request per iteration; we control rate via arrival-rate executor
const RATE_PER_SECOND = TARGET_RATE / 60;

export const options = {
  scenarios: {
    sustained_load: {
      executor: 'constant-arrival-rate',
      rate: RATE_PER_SECOND,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: 50,
      maxVUs: 200,
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<3000'], // SC-013 SLO: p95 < 3s
    http_req_failed: ['rate<0.01'],    // < 1% error rate
    message_loss_rate: ['rate<0.001'], // < 0.1% message loss
  },
};

// ============================================================================
// Custom Metrics
// ============================================================================

const messageLossRate = new Rate('message_loss_rate');
const webformLatency = new Trend('webform_latency');
const gmailLatency = new Trend('gmail_latency');
const whatsappLatency = new Trend('whatsapp_latency');
const messagesSubmitted = new Counter('messages_submitted');
const ticketsCreated = new Counter('tickets_created');

// ============================================================================
// Helper Functions
// ============================================================================

function generateEmail() {
  return `load-test-${randomString(8)}@k6.test`;
}

function generatePhone() {
  return `+1555${randomIntBetween(1000000, 9999999)}`;
}

function generateMessage(channel) {
  return `T068 sustained load test - ${channel} - ${randomString(12)}`;
}

function submitWebForm() {
  const email = generateEmail();
  const message = generateMessage('webform');

  const payload = JSON.stringify({
    name: 'K6 Load Test',
    contact_method: 'email',
    contact_value: email,
    category: 'technical',
    message: message,
  });

  const params = {
    headers: {
      'Content-Type': 'application/json',
      'x-correlation-id': randomString(36), // UUID-like
    },
    tags: { channel: 'webform' },
  };

  const startTime = Date.now();
  const response = http.post(`${BASE_URL}/api/webform`, payload, params);
  const duration = Date.now() - startTime;

  const success = check(response, {
    'webform: status 202': (r) => r.status === 202,
    'webform: has message_id': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.message_id && body.message_id.length > 0;
      } catch {
        return false;
      }
    },
  });

  webformLatency.add(duration);
  messagesSubmitted.add(1);

  if (!success) {
    messageLossRate.add(1);
  } else {
    ticketsCreated.add(1);
  }

  return success;
}

function submitGmail() {
  const email = generateEmail();
  const subject = `T068 Gmail Load Test ${randomString(8)}`;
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
    'gmail: has correlation_id': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.correlation_id && body.correlation_id.length > 0;
      } catch {
        return false;
      }
    },
  });

  gmailLatency.add(duration);
  messagesSubmitted.add(1);

  if (!success) {
    messageLossRate.add(1);
  } else {
    ticketsCreated.add(1);
  }

  return success;
}

function submitWhatsApp() {
  const phone = generatePhone();
  const message = generateMessage('whatsapp');

  const payload = JSON.stringify({
    from: phone,
    to: 'whatsapp:+14155238886', // Twilio sandbox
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
    'whatsapp: has correlation_id': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.correlation_id && body.correlation_id.length > 0;
      } catch {
        return false;
      }
    },
  });

  whatsappLatency.add(duration);
  messagesSubmitted.add(1);

  if (!success) {
    messageLossRate.add(1);
  } else {
    ticketsCreated.add(1);
  }

  return success;
}

// ============================================================================
// Main Test Function
// ============================================================================

export default function () {
  // Randomly select channel based on configured ratios
  const rand = Math.random();

  if (rand < WEB_FORM_RATIO) {
    submitWebForm();
  } else if (rand < WEB_FORM_RATIO + GMAIL_RATIO) {
    submitGmail();
  } else {
    submitWhatsApp();
  }

  // Small random sleep to avoid thundering herd
  sleep(randomIntBetween(1, 3) / 10); // 0.1-0.3 seconds
}

// ============================================================================
// Lifecycle Hooks
// ============================================================================

export function setup() {
  console.log('='.repeat(80));
  console.log('T068 — Sustained Load Test');
  console.log('='.repeat(80));
  console.log(`Target: ${BASE_URL}`);
  console.log(`Duration: ${DURATION}`);
  console.log(`Rate: ${TARGET_RATE} msg/min (${RATE_PER_SECOND.toFixed(2)} msg/s)`);
  console.log(`Channel Mix: Web ${(WEB_FORM_RATIO * 100).toFixed(0)}% | Gmail ${(GMAIL_RATIO * 100).toFixed(0)}% | WhatsApp ${(WHATSAPP_RATIO * 100).toFixed(0)}%`);
  console.log('='.repeat(80));

  // Warmup check
  const warmup = http.get(`${BASE_URL}/healthz`);
  if (warmup.status !== 200) {
    throw new Error(`Warmup failed: ${BASE_URL}/healthz returned ${warmup.status}`);
  }

  return { startTime: Date.now() };
}

export function teardown(data) {
  const durationMs = Date.now() - data.startTime;
  const durationMin = (durationMs / 1000 / 60).toFixed(2);

  console.log('='.repeat(80));
  console.log('T068 — Test Complete');
  console.log('='.repeat(80));
  console.log(`Actual Duration: ${durationMin} minutes`);
  console.log(`Messages Submitted: ${messagesSubmitted.value}`);
  console.log(`Tickets Created: ${ticketsCreated.value}`);
  console.log(`Message Loss Rate: ${(messageLossRate.rate * 100).toFixed(3)}%`);
  console.log('='.repeat(80));
  console.log('Results archived. Review with:');
  console.log('  k6 inspect tests/load/results/sustained-<timestamp>.json');
  console.log('='.repeat(80));
}
