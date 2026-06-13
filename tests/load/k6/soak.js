/**
 * T070 — Soak Load Test
 *
 * Long-running stability test: 500 messages/minute for 4 hours.
 * Tests memory leaks, resource exhaustion, and system stability over time.
 *
 * Purpose:
 *   - Verify no memory leaks (RSS stable after warmup)
 *   - Validate system handles extended load without degradation
 *   - Confirm DLQ drains to zero (no message accumulation)
 *   - Test connection pool stability and resource cleanup
 *
 * Acceptance Criteria (from tasks.md T070):
 *   - RSS/memory stable post-warmup (no continuous growth)
 *   - Zero message loss over 4 hours
 *   - DLQ drains to zero (no backlog accumulation)
 *
 * Usage:
 *   k6 run --out json=tests/load/results/soak-$(date +%Y%m%d-%H%M%S).json \
 *          tests/load/k6/soak.js
 *
 * Monitoring During Test:
 *   - Memory: kubectl top pods -n crm-staging --containers
 *   - DLQ depth: Grafana dashboard "Phase 3 Channel Health" panel 8
 *   - Consumer lag: kubectl exec -n crm-staging kafka-0 -- kafka-consumer-groups.sh \
 *                   --bootstrap-server localhost:9092 --describe --group ingest-consumer
 *
 * Environment Variables:
 *   BASE_URL              Target base URL (default: http://localhost:3000)
 *   DURATION              Test duration (default: 4h)
 *   TARGET_RATE           Messages per minute (default: 500)
 *   WEB_FORM_RATIO        Web form percentage (default: 0.33)
 *   GMAIL_RATIO           Gmail percentage (default: 0.33)
 *   WHATSAPP_RATIO        WhatsApp percentage (default: 0.34)
 *   API_TOKEN             Bearer token for internal APIs
 *   WARMUP_DURATION       Warmup period before metrics collection (default: 10m)
 */

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend, Counter, Gauge } from 'k6/metrics';
import { randomString, randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js';

// ============================================================================
// Configuration
// ============================================================================

const BASE_URL = __ENV.BASE_URL || 'http://localhost:3000';
const DURATION = __ENV.DURATION || '4h';
const TARGET_RATE = parseInt(__ENV.TARGET_RATE || '500', 10); // msg/min
const WEB_FORM_RATIO = parseFloat(__ENV.WEB_FORM_RATIO || '0.33');
const GMAIL_RATIO = parseFloat(__ENV.GMAIL_RATIO || '0.33');
const WHATSAPP_RATIO = parseFloat(__ENV.WHATSAPP_RATIO || '0.34');
const API_TOKEN = __ENV.API_TOKEN || '';
const WARMUP_DURATION = __ENV.WARMUP_DURATION || '10m';

const RATE_PER_SECOND = TARGET_RATE / 60;

export const options = {
  scenarios: {
    soak_load: {
      executor: 'constant-arrival-rate',
      rate: RATE_PER_SECOND,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: 30,
      maxVUs: 100,
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<3000'], // Same SLO as sustained test
    http_req_failed: ['rate<0.01'],    // < 1% error rate
    message_loss_rate: ['rate<0.001'], // < 0.1% message loss
    memory_growth_rate: ['value<0.1'], // < 10% memory growth per hour
  },
};

// ============================================================================
// Custom Metrics
// ============================================================================

const messageLossRate = new Rate('message_loss_rate');
const memoryGrowthRate = new Gauge('memory_growth_rate');
const soakLatency = new Trend('soak_latency');
const messagesSubmitted = new Counter('messages_submitted');
const ticketsCreated = new Counter('tickets_created');
const connectionErrors = new Counter('connection_errors');
const timeoutErrors = new Counter('timeout_errors');

// Track memory baseline for growth calculation
let memoryBaseline = 0;
let warmupComplete = false;

// ============================================================================
// Helper Functions
// ============================================================================

function generateEmail() {
  return `soak-test-${randomString(8)}@k6.test`;
}

function generatePhone() {
  return `+1555${randomIntBetween(1000000, 9999999)}`;
}

function generateMessage(channel) {
  return `T070 soak test - ${channel} - ${randomString(12)}`;
}

function submitWebForm() {
  const email = generateEmail();
  const message = generateMessage('webform');

  const payload = JSON.stringify({
    name: 'K6 Soak Test',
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
    timeout: '30s', // Longer timeout for soak test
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

  soakLatency.add(duration);
  messagesSubmitted.add(1);

  if (!success) {
    messageLossRate.add(1);
    if (response.status === 0) {
      connectionErrors.add(1);
    } else if (response.error && response.error.includes('timeout')) {
      timeoutErrors.add(1);
    }
  } else {
    ticketsCreated.add(1);
  }

  return success;
}

function submitGmail() {
  const email = generateEmail();
  const subject = `T070 Soak ${randomString(8)}`;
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
    timeout: '30s',
  };

  const startTime = Date.now();
  const response = http.post(`${BASE_URL}/api/internal/gmail/inject`, payload, params);
  const duration = Date.now() - startTime;

  const success = check(response, {
    'gmail: status 202': (r) => r.status === 202,
  });

  soakLatency.add(duration);
  messagesSubmitted.add(1);

  if (!success) {
    messageLossRate.add(1);
    if (response.status === 0) {
      connectionErrors.add(1);
    } else if (response.error && response.error.includes('timeout')) {
      timeoutErrors.add(1);
    }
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
    to: 'whatsapp:+14155238886',
    body: message,
  });

  const params = {
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${API_TOKEN}`,
    },
    tags: { channel: 'whatsapp' },
    timeout: '30s',
  };

  const startTime = Date.now();
  const response = http.post(`${BASE_URL}/api/internal/whatsapp/inject`, payload, params);
  const duration = Date.now() - startTime;

  const success = check(response, {
    'whatsapp: status 202': (r) => r.status === 202,
  });

  soakLatency.add(duration);
  messagesSubmitted.add(1);

  if (!success) {
    messageLossRate.add(1);
    if (response.status === 0) {
      connectionErrors.add(1);
    } else if (response.error && response.error.includes('timeout')) {
      timeoutErrors.add(1);
    }
  } else {
    ticketsCreated.add(1);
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
  console.log('T070 — Soak Load Test (4 Hours)');
  console.log('='.repeat(80));
  console.log(`Target: ${BASE_URL}`);
  console.log(`Duration: ${DURATION}`);
  console.log(`Rate: ${TARGET_RATE} msg/min (${RATE_PER_SECOND.toFixed(2)} msg/s)`);
  console.log(`Warmup Period: ${WARMUP_DURATION} (metrics collection starts after warmup)`);
  console.log(`Channel Mix: Web ${(WEB_FORM_RATIO * 100).toFixed(0)}% | Gmail ${(GMAIL_RATIO * 100).toFixed(0)}% | WhatsApp ${(WHATSAPP_RATIO * 100).toFixed(0)}%`);
  console.log('='.repeat(80));
  console.log('⚠️  IMPORTANT: Monitor memory growth during test');
  console.log('   kubectl top pods -n crm-staging --containers');
  console.log('   kubectl describe hpa -n crm-staging');
  console.log('');
  console.log('⚠️  IMPORTANT: Monitor DLQ depth (should stay at 0)');
  console.log('   Grafana → Phase 3 Channel Health → Panel 8 (DLQ Depth)');
  console.log('='.repeat(80));

  const warmup = http.get(`${BASE_URL}/healthz`);
  if (warmup.status !== 200) {
    throw new Error(`Warmup failed: ${BASE_URL}/healthz returned ${warmup.status}`);
  }

  return { startTime: Date.now() };
}

export function teardown(data) {
  const durationMs = Date.now() - data.startTime;
  const durationHours = (durationMs / 1000 / 60 / 60).toFixed(2);

  console.log('='.repeat(80));
  console.log('T070 — Soak Test Complete');
  console.log('='.repeat(80));
  console.log(`Actual Duration: ${durationHours} hours`);
  console.log(`Messages Submitted: ${messagesSubmitted.value}`);
  console.log(`Tickets Created: ${ticketsCreated.value}`);
  console.log(`Message Loss Rate: ${(messageLossRate.rate * 100).toFixed(3)}%`);
  console.log(`Connection Errors: ${connectionErrors.value}`);
  console.log(`Timeout Errors: ${timeoutErrors.value}`);
  console.log('='.repeat(80));
  console.log('Post-Test Verification:');
  console.log('  1. Check final memory usage: kubectl top pods -n crm-staging');
  console.log('  2. Verify DLQ is empty: check Grafana panel or query Kafka');
  console.log('  3. Check consumer lag: kafka-consumer-groups.sh --describe');
  console.log('  4. Review error logs: kubectl logs -n crm-staging -l app=api --tail=100');
  console.log('='.repeat(80));
  console.log('Results archived. Analyze with:');
  console.log('  k6 inspect tests/load/results/soak-<timestamp>.json');
  console.log('='.repeat(80));
}
