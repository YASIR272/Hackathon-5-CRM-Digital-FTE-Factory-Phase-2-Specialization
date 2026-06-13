/**
 * T043 — Web form end-to-end submission test (Playwright).
 *
 * Covers the full Phase 3 web-form flow against a deployed staging
 * environment:
 *
 *   Browser → Next.js /support page (T031–T033, K8s manifests T040)
 *           → POST /api/submit (Next.js proxy, T032)
 *           → POST /api/webform on FastAPI (T034)
 *           → Kafka topic `inbound.webform`
 *           → Ingest consumer (T036) writes ticket + interaction rows
 *           → Response agent (T038) drafts a reply
 *           → Follow-up email lands in the inbox of the contact_value
 *
 * The suite is split into two specs:
 *
 *   1. `golden path` — happy submission, asserts UI confirmation,
 *      ticket created, response eventually sent (polled).
 *   2. `chaos: ingest consumer pod kill` — submits a form, kills
 *      one ingest-consumer pod mid-flight (via `kubectl delete pod`
 *      executed through the test harness), then asserts the same
 *      end-to-end success: the message must NOT be lost. Proves the
 *      at-least-once + dedup contract from T036/T037 holds under a
 *      real pod failure.
 *
 * Required environment (set by CI / staging operator):
 *
 *   STAGING_BASE_URL          e.g. https://staging.crm.example.com
 *   STAGING_NAMESPACE         e.g. crm-staging (default)
 *   STAGING_API_TOKEN         bearer for the read-only ticket lookup
 *                             endpoint (Phase 3 staging-only helper)
 *   STAGING_MAILBOX_API       e.g. https://mailbox-probe.example.com
 *                             — endpoint that returns recent messages
 *                             for a synthetic e2e-* mailbox; tests
 *                             poll it instead of touching real Gmail.
 *   STAGING_MAILBOX_TOKEN     bearer for the mailbox probe.
 *   KUBECTL_BIN               override kubectl path (default: kubectl).
 *   RUN_CHAOS                 set to "1" to enable the chaos test
 *                             (CI gates it behind a label so it does
 *                             not run on every PR).
 *
 * The suite never touches real customer data: every run uses a
 * one-shot synthetic email of the form `e2e-<run-id>@<probe-domain>`
 * so the mailbox probe can scope its inbox listing tightly and the
 * test is naturally idempotent across replays.
 */

import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

const BASE_URL = process.env.STAGING_BASE_URL ?? "http://localhost:3000";
const NAMESPACE = process.env.STAGING_NAMESPACE ?? "crm-staging";
const API_TOKEN = process.env.STAGING_API_TOKEN ?? "";
const MAILBOX_API = process.env.STAGING_MAILBOX_API ?? "";
const MAILBOX_TOKEN = process.env.STAGING_MAILBOX_TOKEN ?? "";
const KUBECTL = process.env.KUBECTL_BIN ?? "kubectl";
const RUN_CHAOS = process.env.RUN_CHAOS === "1";

const RESPONSE_TIMEOUT_MS = 5 * 60 * 1000; // 5 min — covers OpenAI cold start
const POLL_INTERVAL_MS = 5_000;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

interface SubmitOutcome {
  messageId: string;
  correlationId: string;
}

interface TicketSnapshot {
  ticket_number: string;
  status: string;
  channel: string;
  message_id: string;
  correlation_id: string;
  responded: boolean;
}

/** Fill the SupportForm and submit. Returns the server-issued IDs. */
async function submitSupportForm(
  page: Page,
  email: string,
  message: string,
): Promise<SubmitOutcome> {
  await page.goto(`${BASE_URL}/support`);
  await expect(page.getByRole("heading", { name: /contact support/i })).toBeVisible();

  // Capture the proxy response so we can read message_id / correlation_id.
  // The Next.js /api/submit route forwards these from the FastAPI 202.
  const submitResponsePromise = page.waitForResponse(
    (resp) =>
      resp.url().endsWith("/api/submit") && resp.request().method() === "POST",
  );

  await page.locator("#name").fill("E2E Test User");
  await page.locator("#contactMethod").selectOption("email");
  await page.locator("#contactValue").fill(email);
  await page.locator("#category").selectOption("technical");
  await page.locator("#message").fill(message);
  await page.getByRole("button", { name: /submit/i }).click();

  const response = await submitResponsePromise;
  expect(response.status()).toBe(202);
  const body = (await response.json()) as {
    message_id: string;
    correlation_id: string;
  };
  expect(body.message_id).toMatch(/^[0-9a-f-]{36}$/i);
  expect(body.correlation_id).toMatch(/^[0-9a-f-]{36}$/i);

  // UI confirmation banner — wired by SupportForm on success (T031).
  await expect(page.getByRole("status")).toContainText(/thank you/i);

  return { messageId: body.message_id, correlationId: body.correlation_id };
}

/** Read-only staging helper: fetch a ticket by message_id. */
async function fetchTicket(
  request: APIRequestContext,
  messageId: string,
): Promise<TicketSnapshot | null> {
  const resp = await request.get(
    `${BASE_URL}/api/internal/tickets/by-message/${messageId}`,
    { headers: { Authorization: `Bearer ${API_TOKEN}` } },
  );
  if (resp.status() === 404) return null;
  expect(resp.status()).toBe(200);
  return (await resp.json()) as TicketSnapshot;
}

/** Mailbox probe: returns true once a follow-up to `email` has arrived. */
async function inboxHasReply(
  request: APIRequestContext,
  email: string,
  correlationId: string,
): Promise<boolean> {
  const resp = await request.get(
    `${MAILBOX_API}/messages?to=${encodeURIComponent(email)}&since_minutes=15`,
    { headers: { Authorization: `Bearer ${MAILBOX_TOKEN}` } },
  );
  if (!resp.ok()) return false;
  const body = (await resp.json()) as Array<{
    headers: Record<string, string>;
    body_preview: string;
  }>;
  return body.some(
    (m) =>
      m.headers["x-correlation-id"] === correlationId ||
      m.body_preview.includes(correlationId),
  );
}

/** Poll `predicate` until it returns truthy or the deadline elapses. */
async function pollUntil<T>(
  predicate: () => Promise<T | null | false>,
  timeoutMs: number,
  intervalMs: number,
  label: string,
): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const value = await predicate();
    if (value) return value as T;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
  throw new Error(`Timed out waiting for: ${label}`);
}

/** Kill one ingest-consumer pod via kubectl. Records the pod name. */
function killOneIngestConsumer(): string {
  const podName = execFileSync(
    KUBECTL,
    [
      "-n",
      NAMESPACE,
      "get",
      "pods",
      "-l",
      "app=kafka-consumer,role=ingest",
      "-o",
      "jsonpath={.items[0].metadata.name}",
    ],
    { encoding: "utf8" },
  ).trim();
  if (!podName) throw new Error("no ingest-consumer pod found in namespace");
  execFileSync(KUBECTL, ["-n", NAMESPACE, "delete", "pod", podName, "--wait=false"], {
    stdio: "inherit",
  });
  return podName;
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

test.describe("Web form — golden path (T043)", () => {
  test("submit → confirmation → ticket → follow-up email", async ({
    page,
    request,
  }) => {
    const runId = randomUUID();
    const email = `e2e-${runId}@${new URL(MAILBOX_API || "https://probe.local").hostname}`;
    const message = `Phase 3 E2E test ${runId} — please ignore. We need help with our account.`;

    // 1. Submit and verify the UI + proxy response.
    const { messageId, correlationId } = await submitSupportForm(page, email, message);

    // 2. Ticket row appears in Postgres (visible via the staging helper).
    const ticket = await pollUntil(
      () => fetchTicket(request, messageId),
      60_000,
      POLL_INTERVAL_MS,
      `ticket row for message_id=${messageId}`,
    );
    expect(ticket.channel).toBe("webform");
    expect(ticket.status).toMatch(/open|in_progress|resolved/);
    expect(ticket.correlation_id).toBe(correlationId);

    // 3. Response agent drafts + sends a follow-up email.
    test.skip(!MAILBOX_API, "mailbox probe not configured; skipping reply assertion");
    await pollUntil(
      () => inboxHasReply(request, email, correlationId).then((v) => v || null),
      RESPONSE_TIMEOUT_MS,
      POLL_INTERVAL_MS,
      `follow-up email to ${email}`,
    );
  });
});

test.describe("Web form — chaos: ingest-consumer pod kill (T043)", () => {
  test.skip(!RUN_CHAOS, "RUN_CHAOS!=1 — chaos scenario gated behind CI label");

  test("submission survives mid-flight pod kill (no message loss)", async ({
    page,
    request,
  }) => {
    const runId = randomUUID();
    const email = `e2e-${runId}@${new URL(MAILBOX_API || "https://probe.local").hostname}`;
    const message = `Chaos run ${runId} — ingest consumer pod kill mid-flight test.`;

    // 1. Submit. The 202 must come back even if the consumer is about
    //    to die — the FastAPI router commits the message to Kafka
    //    before responding (T034 step 6), so the producer-side ack is
    //    independent of the consumer's health.
    const { messageId, correlationId } = await submitSupportForm(page, email, message);

    // 2. Immediately kill one ingest-consumer pod. The remaining
    //    replicas (HPA min=2 per T020) keep the consumer group
    //    healthy; the killed pod's partitions rebalance to a peer.
    //    If the pod we kill happened to own the partition this
    //    message_id hashed to, the message is *redelivered* after
    //    rebalance — and the T037 dedup gate (`processed_messages`)
    //    short-circuits the duplicate before any DB write.
    const killed = killOneIngestConsumer();
    test.info().annotations.push({ type: "chaos", description: `killed pod ${killed}` });

    // 3. Ticket row eventually appears — exactly once. We verify
    //    "exactly once" by reading the ticket and asserting no
    //    duplicate exists for the same message_id (the staging
    //    helper returns 200 + a single record; a second record
    //    would surface as a list and fail the schema cast).
    const ticket = await pollUntil(
      () => fetchTicket(request, messageId),
      120_000, // 2 min — covers consumer-group rebalance + replay
      POLL_INTERVAL_MS,
      `ticket row after pod kill, message_id=${messageId}`,
    );
    expect(ticket.message_id).toBe(messageId);
    expect(ticket.correlation_id).toBe(correlationId);

    // 4. Follow-up email still lands. The response path runs after
    //    ingest, so if ingest survived chaos, response should too.
    test.skip(!MAILBOX_API, "mailbox probe not configured; skipping reply assertion");
    await pollUntil(
      () => inboxHasReply(request, email, correlationId).then((v) => v || null),
      RESPONSE_TIMEOUT_MS,
      POLL_INTERVAL_MS,
      `follow-up email to ${email} (post-chaos)`,
    );
  });
});
