# Phase 3 Operations Runbook

This runbook is the on-call cheat-sheet for the Phase 3 channels. Each
channel section is self-contained: open the anchor, work the checks
top-to-bottom, escalate only after the documented mitigations have
been tried.

> **Conventions**
>
> - All commands assume the on-call has `kubectl` context set to
>   `crm-staging` (or `crm-prod` once Phase 3 is promoted).
> - Replace `<message_id>` / `<correlation_id>` with the UUIDs from
>   the user-facing error or the Tempo trace.
> - The Grafana dashboard `phase3-channel-health` (UID
>   `phase3-channel-health`) is the first place to look for any
>   channel-shaped problem.

## Channels

- [Web form](#webform)
- [Gmail](#gmail)
- [WhatsApp](#whatsapp)
- [DLQ handler](#dlq-handler)

---

## Webform

The web form is the public, unauthenticated channel:

```
Browser → Next.js /support (T031–T033, K8s T040)
        → /api/submit proxy (T032)
        → FastAPI POST /api/webform (T034)
        → Kafka inbound.webform
        → ingest-consumer (T036) → Postgres (tickets, interactions)
        → response agent (T038) → Gmail send → customer inbox
```

The acceptance SLO for this channel is **SC-013: p95 submission
latency < 3 s** measured at the FastAPI router.

### Health checks (run in this order)

1. **Public reachability**

   ```bash
   curl -fsS -o /dev/null -w "%{http_code}\n" https://<staging>/support/
   ```

   Expected: `200`. If non-200, jump to *Common failure: ingress / Next.js
   pod*.

2. **Backend reachability (in-cluster, from any pod with curl)**

   ```bash
   kubectl -n crm-staging run curl-once --image=curlimages/curl:8.10.1 \
     --rm -it --restart=Never -- \
     curl -fsS -o /dev/null -w "%{http_code}\n" \
     http://api.crm-staging.svc.cluster.local/healthz
   ```

   Expected: `200`. If non-200, the public 200 is misleading — the
   Next.js app is up but the FastAPI tier is not.

3. **Kafka topic health**

   ```bash
   kubectl -n crm-staging exec -it deploy/kafka-broker-0 -- \
     kafka-topics.sh --bootstrap-server localhost:9092 \
     --describe --topic inbound.webform
   ```

   Expected: 3 partitions, `Leader` set on each, `Isr` size ≥ 2. A
   missing leader = consumer group cannot make progress.

4. **Consumer group lag**

   ```bash
   kubectl -n crm-staging exec -it deploy/kafka-broker-0 -- \
     kafka-consumer-groups.sh --bootstrap-server localhost:9092 \
     --describe --group ingest-consumer
   ```

   Expected: `LAG` < 50 per partition under steady state. Sustained lag
   > 500 for > 5 min is the page-the-on-call threshold.

5. **DLQ depth (negative health signal)**

   On the `phase3-channel-health` Grafana dashboard, *Web form
   submissions/s* + *Web form error ratio (5m)* tell you the inbound
   shape; `dlq_depth_total{topic="inbound.webform.dlq"}` tells you how
   many messages have given up retrying. Steady state should be **0**.

6. **End-to-end smoke (synthetic)**

   ```bash
   curl -i -X POST https://<staging>/api/submit \
     -H "content-type: application/json" \
     -H "x-csrf-token: $(uuidgen)" \
     --cookie "crm_csrf=$(uuidgen)"  \
     -d '{"name":"smoke","contact_method":"email",
          "contact_value":"smoke@example.test","message":"runbook smoke check"}'
   ```

   Expected: `202 Accepted` with `message_id` + `correlation_id` in the
   body. (For staging only — the values must match between header and
   cookie.)

### Common failure modes and mitigations

> All failure modes are surfaced in the structured FastAPI log line as
> `event="webform.rejected"` with a `detail` field — grep Loki on
> `{app="api"} | json | detail=~"csrf_.*|rate_limit_.*|recaptcha_.*"`.

#### CSRF: `403 detail=csrf_token_invalid`

- **Symptom**: spike in 403s on `/api/webform`, users report "form
  errored on submit".
- **Cause**: header `x-csrf-token` did not match cookie `crm_csrf`.
  Usually a clock skew between the Next.js middleware and the user's
  browser, an expired session, or a CDN cache stripping the cookie.
- **Mitigation**:
  1. Confirm the Next.js pods are healthy (`kubectl -n crm-staging get
     pods -l app=web-form`). A failed deploy can ship a middleware that
     mints a token without setting the cookie.
  2. Inspect a failing request's headers in browser dev-tools. If the
     `crm_csrf` cookie is missing, the issue is upstream of FastAPI —
     restart the web-form deployment to force a fresh middleware run:

     ```bash
     kubectl -n crm-staging rollout restart deploy/web-form
     ```
  3. If a CDN sits in front of the ingress, confirm `Set-Cookie` and
     `Cookie` are in the cache key allowlist.

#### Rate limit (per-IP): `429 detail=rate_limit_ip_exceeded`

- **Symptom**: a single IP is being throttled at the 21st request /
  hour. Often a corporate NAT or a misbehaving client retrying in a
  loop.
- **Mitigation**:
  1. Pull the offending IP from the log line (`client_ip`) and confirm
     traffic shape with:

     ```bash
     kubectl -n crm-staging exec -it deploy/redis -- \
       redis-cli get webform:rate:ip:<ip>
     ```
  2. If legitimate (e.g. a school / office NAT during onboarding),
     temporarily clear the key so the user can retry:

     ```bash
     kubectl -n crm-staging exec -it deploy/redis -- \
       redis-cli del webform:rate:ip:<ip>
     ```
  3. If abusive, leave it throttled and add the IP to the ingress
     `nginx.ingress.kubernetes.io/whitelist-source-range` deny path —
     do **not** edit the application limit in a hot patch.

#### Rate limit (per-customer): `429 detail=rate_limit_customer_exceeded`

- **Symptom**: a single email/phone tripping 100/hour.
- **Mitigation**: same as per-IP, but the Redis key is
  `webform:rate:customer:<contact_value.lower()>`. Almost always
  resolves to a script or a stuck retry loop on the customer side; do
  **not** raise the application limit without an ADR.

#### reCAPTCHA: `400 detail=recaptcha_token_required` / `recaptcha_verification_failed` / `recaptcha_score_too_low`

- **Symptom**: 400s with one of the three details above.
- **Causes & mitigations**:
  - `recaptcha_token_required`: client did not send a token. Check
    that `NEXT_PUBLIC_RECAPTCHA_SITE_KEY` is populated in the
    `web-form-config` ConfigMap (T040). If the site key is missing in
    prod, the client widget never renders, the user submits without
    a token, and FastAPI rejects.
  - `recaptcha_verification_failed`: Google rejected the verification
    call. Check `RECAPTCHA_SECRET_KEY` is current — rotated keys are a
    common cause. Run the secret-rotation runbook (TODO: T067) if so.
  - `recaptcha_score_too_low`: Google flagged the user as a likely
    bot. This is expected background noise (≤ 1 % of submissions).
    Spike > 5 % is suspicious — check the dashboard and consider
    raising the threshold via ADR (current threshold: `0.5`, set in
    `services/api/routers/webform.py`).

#### Kafka publish failure: `502 detail=upstream_unavailable`

- **Symptom**: 502s on `/api/webform`, surfaced to the user as a
  generic "we couldn't accept your form" message.
- **Cause**: `aiokafka` `send_and_wait` raised — broker quorum loss,
  topic missing, or producer-side timeout.
- **Mitigation**:
  1. Confirm the topic exists and has a leader (health check 3 above).
  2. Confirm broker pods are running:

     ```bash
     kubectl -n crm-staging get pods -l app=kafka
     ```
  3. If the broker is healthy, restart the FastAPI tier to recycle
     the producer connection pool:

     ```bash
     kubectl -n crm-staging rollout restart deploy/api
     ```
  4. The submitting user is **never** lost on a 502 — the FastAPI
     router rejects before persisting, so the customer gets an error
     and can retry. There is no DLQ entry to drain.

#### DLQ depth climbing on `inbound.webform.dlq`

- **Symptom**: dashboard shows non-zero DLQ depth for > 5 min. Alert
  fires per `services/dlq-handler/src/parker.py` (T039).
- **Cause**: the ingest consumer's intent classification or DB write
  has been failing for 3 deliveries in a row, so the message has been
  parked.
- **Mitigation** (in order):
  1. Pull a sample of parked messages:

     ```bash
     kubectl -n crm-staging exec -it deploy/dlq-handler -- \
       python -m services.dlq_handler.cli peek \
       --topic inbound.webform.dlq --limit 5
     ```
  2. Read the `error` header on each — the DLQ handler tags every
     parked message with the last exception class.
  3. If the cause is a transient (DB connection reset, OpenAI 5xx),
     replay:

     ```bash
     kubectl -n crm-staging exec -it deploy/dlq-handler -- \
       python -m services.dlq_handler.cli replay \
       --topic inbound.webform.dlq --max 100
     ```
  4. If the cause is structural (schema drift, bad envelope), open an
     incident, do **not** replay, and route to the relevant team.

### Escalation

- **L1 → L2**: any of the above mitigations did not clear the symptom
  within 15 min, *or* DLQ depth is climbing without an obvious cause.
- **L2 → architect**: structural failure (envelope schema drift,
  Kafka topic-config drift, or FastAPI rejecting a contract that the
  Next.js client is honouring). Reference the OpenAPI contract at
  `specs/001-phase3-integration/contracts/webform.openapi.yaml`
  (T035) before paging.

### Related artefacts

| Component                | Path                                                                               |
| ------------------------ | ---------------------------------------------------------------------------------- |
| FastAPI router           | `services/api/routers/webform.py` (T034)                                           |
| OpenAPI contract         | `specs/001-phase3-integration/contracts/webform.openapi.yaml` (T035)               |
| Ingest consumer          | `services/kafka-consumer/src/ingest_consumer.py` (T036)                            |
| Dedup helper             | `database/migrations/002_processed_messages.up.sql` + T037 helper                  |
| DLQ handler              | `services/dlq-handler/src/replayer.py` + `parker.py` (T039)                        |
| Web form (Next.js)       | `web/src/app/(public)/support/page.tsx`, `web/src/components/SupportForm.tsx`      |
| K8s manifests            | `deployments/k8s/base/web-form/` (T040), `deployments/k8s/base/dlq-handler/` (T041) |
| Grafana panels           | `observability/grafana/dashboards/channel-health.json` panels 5–7 (T042)           |
| E2E + chaos test         | `tests/e2e/webform/submission.spec.ts` (T043)                                      |

---

## Gmail

```text
Browser → Gmail inbox (real mailbox)            ← external user
        → Gmail watch (Pub/Sub push)            ← GCP
        → Pub/Sub subscription (gmail‑ingest)   ← K8s consumer
        → History fetch (checkpoint)            ← service
        → Deduplication (processed_messages)    ← DB helper
        → Ticket creation (Postgres)            ← service
        → Outbound reply (threaded Gmail send)  ← service
```

**Health checks (run in this order)**

1. **Watch registration** – verify the Gmail watch is active and the Pub/Sub
   subscription exists.

   ```bash
   # List the watch channel for the service account used by gmail‑ingest.
   gcloud alpha gmail users watches list --user=me \
     --impersonate-service-account=$(kubectl -n crm-staging get secret gmail-service-account -o jsonpath={.data.email}\n | base64 -d)
   ```

   Expected: a JSON object with a non‑empty `expiration` timestamp. If the watch is
   missing or expired, continue to *Common failure: watch expired*.

2. **Pub/Sub subscription health** – ensure the `gmail-ingest-push`
   subscription has a healthy **push** endpoint and no backlog. Gmail
   ingestion uses **Google Cloud Pub/Sub** (push-based), *not* Kafka.

   ```bash
   gcloud pubsub subscriptions describe gmail-ingest-push \
     --project=$GCP_PROJECT \
     --format='value(name,pushConfig.pushEndpoint,ackDeadlineSeconds)'
   gcloud pubsub subscriptions pull gmail-ingest-push \
     --project=$GCP_PROJECT --limit=0 --format='value(numUndeliveredMessages)'
   ```

   Expected: a non-empty `pushEndpoint` pointing at the in-cluster
   handler (`https://gmail-integration.crm-staging.svc/pubsub/push`)
   and `numUndeliveredMessages` < 20. A sustained backlog > 500
   indicates the push handler (`pubsub_handler.py`, T046) is failing
   to ack — check its logs for `event="gmail.pubsub.security_violation"`
   or 5xx responses.

3. **Checkpoint liveness** – the `gmail-checkpoint` ConfigMap stores the last
   processed history token. Verify it is being updated.

   ```bash
   kubectl -n crm-staging get configmap gmail-checkpoint -o jsonpath={.data.last_history_id}
   ```

   Expected: a non‑empty string that changes every successful fetch (compare
   before/after a test run).

4. **Deduplication table size** – sanity‑check the `processed_messages`
   table for growth; stale entries older than 30 days can be pruned.

   ```bash
   psql "postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@$POSTGRES_HOST/$POSTGRES_DB" \
     -c "SELECT count(*) FROM processed_messages WHERE created_at > now() - interval '30 days';"
   ```

   Expected: count roughly matches the number of inbound Gmail messages in the
   last 30 days (≈ few hundred). Sudden spikes indicate duplicate processing.

5. **Ticket row existence** – confirm the ticket was written to the
   `tickets` table.

   ```bash
   psql "postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@$POSTGRES_HOST/$POSTGRES_DB" \
     -c "SELECT id, correlation_id, subject FROM tickets WHERE correlation_id = '<correlation_id>';"
   ```

   Expected: a single row with the same `correlation_id` used by the inbound
   Gmail message.

6. **Outbound threaded reply** – verify the reply was sent and carries the
   `In-Reply-To` header linking it to the original thread.

   ```bash
   curl -s -H "Authorization: Bearer $MAILBOX_TOKEN" \
        "$MAILBOX_API/gmail/messages?to=$(echo $RECIPIENT | urlencode)&since_minutes=15" |
     jq -r '.[] | select(.headers["Message-ID"] | contains($CORRELATION_ID)) | .headers["In-Reply-To"]'
   ```

   Expected: the `In-Reply-To` header matches the `Message-ID` of the original
   inbound message.

**Common failure modes**

- *Watch expired / revoked* – `gcloud` list shows no active watch or the
  `expiration` is in the past.
  - **Mitigation**: Re‑create the watch via the `gmail‑watch‑renew` CronJob:
    ```bash
    kubectl -n crm-staging rollout restart deploy/gmail-watch-renew
    ```
    Verify the new expiration (step 1) is > 24 h.

- *Pub/Sub subscription backlog* – `LAG` > 500 persists after 5 min.
  - **Mitigation**: Scale the ingest consumer horizontally (min replicas = 3):
    ```bash
    kubectl -n crm-staging scale deployment gmail-ingest --replicas=3
    ```
    Then monitor the lag; if it does not drain, investigate the
    `gmail‑ingest` logs for processing errors.

- *Checkpoint stale* – the `last_history_id` does not change after a test run.
  - **Mitigation**: Restart the ingest service to force a fresh fetch:
    ```bash
    kubectl -n crm-staging rollout restart deploy/gmail-ingest
    ```
    If the issue persists, check the service account scopes for `gmail.readonly`
    and the OAuth token health (see event `gmail.oauth.token_rotated`).

- *Deduplication spike* – `processed_messages` count jumps dramatically.
  - **Mitigation**: Inspect recent entries for duplicate `message_id`s:
    ```bash
    psql "postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@$POSTGRES_HOST/$POSTGRES_DB" \
      -c "SELECT message_id, count(*) FROM processed_messages GROUP BY message_id HAVING count(*) > 1;"
    ```
    If many duplicates appear, the watch may be delivering the same history
    token repeatedly – restart the watch (see above).

- *Ticket not created* – query in step 5 returns no rows.
  - **Mitigation**: Check the ingest logs for `event="gmail.ingest.failed"` and
    look for DB errors (`psql: could not connect…`). Restart the DB pod if the
    connection pool is exhausted:
    ```bash
    kubectl -n crm-staging rollout restart statefulset/postgres
    ```

- *Outbound reply missing* – inbox poll returns nothing.
  - **Mitigation**: Verify the Gmail send service credentials are still valid:
    ```bash
    kubectl -n crm-staging exec deploy/gmail-outbound -- \
      python -c "import google.auth; print(google.auth.default())"
    ```
    Rotate the secret if the token is expired (see `gmail.oauth.token_rotated`).

- *Loki query – security violation* – `gmail.pubsub.security_violation` spikes.
  - **Mitigation**: Inspect recent logs:
    ```bash
    loki-query "{app=\"gmail-ingest\"} |= \"gmail.pubsub.security_violation\" | json | line_format \"{{.message}}\"" --since 15m
    ```
    Identify the malformed message and discard it via the DLQ handler.

- *Loki query – watch renewal failures* – `gmail.watch.renewed` error events.
  - **Mitigation**: Run:
    ```bash
    loki-query "{app=\"gmail-watch-renew\"} |= \"gmail.watch.renewed\"" --since 30m
    ```
    If failures exceed a threshold, manually trigger a watch recreation.

- *Loki query – outbound send failures* – `gmail.outbound.sent` with `error` field.
  - **Mitigation**:
    ```bash
    loki-query "{app=\"gmail-outbound\"} |= \"gmail.outbound.sent\" | json | logfmt" --since 10m
    ```
    Retry the failed message ID via the resend‑job:
    ```bash
    kubectl -n crm-staging rollout restart deploy/gmail-outbound-resend
    ```

**Escalation ladder**

- *Watch expired / revoked* – `gcloud` list shows no active watch or the
  `expiration` is in the past.
  - **Mitigation**: Re‑create the watch via the `gmail‑watch‑renew` CronJob:
    ```bash
    kubectl -n crm-staging rollout restart deploy/gmail-watch-renew
    ```
    Verify the new expiration (step 1) is > 24 h.

- *Pub/Sub subscription backlog* – `LAG` > 500 persists after 5 min.
  - **Mitigation**: Scale the ingest consumer horizontally (min replicas = 3):
    ```bash
    kubectl -n crm-staging scale deployment gmail-ingest --replicas=3
    ```
    Then monitor the lag; if it does not drain, investigate the
    `gmail‑ingest` logs for processing errors.

- *Checkpoint stale* – the `last_history_id` does not change after a test run.
  - **Mitigation**: Restart the ingest service to force a fresh fetch:
    ```bash
    kubectl -n crm-staging rollout restart deploy/gmail-ingest
    ```
    If the issue persists, check the service account scopes for `gmail.readonly`
    and the OAuth token health (see event `gmail.oauth.token_rotated`).

- *Deduplication spike* – `processed_messages` count jumps dramatically.
  - **Mitigation**: Inspect recent entries for duplicate `message_id`s:
    ```bash
    psql "postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@$POSTGRES_HOST/$POSTGRES_DB" \
      -c "SELECT message_id, count(*) FROM processed_messages GROUP BY message_id HAVING count(*) > 1;"
    ```
    If many duplicates appear, the watch may be delivering the same history
    token repeatedly – restart the watch (see above).

- *Ticket not created* – query in step 5 returns no rows.
  - **Mitigation**: Check the ingest logs for `event="gmail.ingest.failed"` and
    look for DB errors (`psql: could not connect…`). Restart the DB pod if the
    connection pool is exhausted:
    ```bash
    kubectl -n crm-staging rollout restart statefulset/postgres
    ```

- *Outbound reply missing* – inbox poll returns nothing.
  - **Mitigation**: Verify the Gmail send service credentials are still valid:
    ```bash
    kubectl -n crm-staging exec deploy/gmail-outbound -- \
      python -c "import google.auth; print(google.auth.default())"
    ```
    Rotate the secret if the token is expired (see `gmail.oauth.token_rotated`).

**Escalation ladder**

- **L1 → L2** – any mitigation above does not resolve the symptom within 15 min,
  or you see repeated `gmail.watch.renewed` failures in Loki.
- **L2 → Architect** – structural problems such as missing OAuth scopes,
  persistent watch revocations, or schema drift in `processed_messages`.
  Reference the design doc `docs/architecture/gmail_flow.md` before paging.

**Related artefacts**

| Component                      | Path                                                                                                                       |
| ------------------------------ | -------------------------------------------------------------------------------------------------------------------------- |
| Pub/Sub push handler           | `services/gmail-integration/src/pubsub_handler.py` (T046)                                |
| Watch renewer (code + cron)    | `services/gmail-integration/src/watch_renewer.py` + `deployments/k8s/base/gmail-integration/cronjob.yaml` (T047) |
| History checkpoint             | `services/gmail-integration/src/history_checkpoint.py` (T048)                            |
| Outbound threaded sender       | `services/gmail-integration/src/outbound.py` (T049)                                      |
| OpenAPI contract               | `specs/001-phase3-integration/contracts/gmail-webhook.openapi.yaml` (T050)               |
| ExternalSecret + SIGHUP reload | `deployments/k8s/secrets/gmail-integration-externalsecret.yaml` + `services/gmail-integration/src/secret_reload.py` (T051) |
| Dedup helper                   | `database/migrations/002_processed_messages.up.sql` (T037)                               |
| Ingest consumer (shared)       | `services/kafka-consumer/src/ingest_consumer.py` (T036)                                  |
| Grafana Gmail panel            | `observability/grafana/dashboards/channel-health.json` (panel 9)                         |
| E2E + chaos test (this batch)  | `tests/e2e/gmail/ingest.spec.py` (T054)                                                  |
| Runbook section                | `docs/runbook.md#gmail` (this document, T055)                                            |

---

## WhatsApp

The WhatsApp channel runs against Twilio's Business API (sandbox in
staging, production WABA once promoted). The flow is the inverse shape
of Gmail's: Twilio holds the customer-facing identity and posts every
inbound message to our public ingress; outbound replies go back through
the Twilio REST API and are bound by Meta's binding 24-hour
customer-care policy.

```
Customer phone
  └── WhatsApp app → Meta cloud
        └── Twilio (sandbox / WABA)
              └── HTTPS POST signed with HMAC-SHA1
                    → ingress.crm-staging
                          → whatsapp-integration POST /whatsapp/webhook   (T056)
                                ├── X-Twilio-Signature verify             (T057)
                                ├── MessageSid dedup (processed_messages) (T058)
                                ├── publish inbound.whatsapp              (Kafka)
                                └── ingest-consumer → ticket + interaction
                                      └── response-consumer (T038)
                                            └── outbound.whatsapp
                                                  └── outbound sender    (T059)
                                                        ├── 24h session window guard
                                                        ├── send_freeform | send_template | suppress
                                                        └── Twilio REST → customer phone
```

### Sandbox onboarding (new tester)

This is the **acceptance gate for T063** — a brand-new tester must be
able to opt into the staging sandbox using only what is in this
section. No Slack DMs, no internal wiki tabs.

1. Get the sandbox WhatsApp number and the **join code** from the
   Twilio console (Console → Messaging → Try it out → Send a WhatsApp
   message → "Sandbox settings"). Both values rotate when the sandbox
   is recreated; current values live in the password manager under
   `crm-phase3 / twilio / sandbox` (entry rotates every quarter — if
   the date stamp on that entry is older than 90 days, page on-call
   before sharing with a tester).
2. On the tester's personal phone, save the sandbox number as a
   contact (any name; the contact must exist before WhatsApp will
   route to it).
3. From WhatsApp, send the message `join <code>` to the sandbox
   number. Twilio replies with `Connected to sandbox <env>. Reply
   with stop to leave.` within ~5 s. **If the reply does not arrive
   inside 30 s**, the most likely causes are (a) the join code was
   rotated upstream — re-fetch from the console, (b) the tester is on
   a corporate WhatsApp account that blocks unknown numbers — switch
   to a personal account, or (c) the sandbox is paused — see
   "Common failure modes" below.
4. Verify the receiver-side log emitted the join. The join itself
   does not flow through `/whatsapp/webhook` (Twilio handles it
   internally), but the **first real message** from the joined
   number does. Send any text (e.g. `hello`) and confirm:
   ```
   kubectl -n crm-staging logs -l app=whatsapp-integration --tail=20 \
     | jq 'select(.event=="whatsapp.webhook.verified")'
   ```
   The structured log line carries `message_sid`, `from`, `to`,
   `num_media`, and `correlation_id`. If the line is absent, jump to
   the **Health checks** section below — the public route or the
   signature verifier is broken, not the join flow.
5. Confirm an outbound reply lands within 30 s on the tester's
   phone. The reply is the response-consumer (T038) → outbound
   sender (T059) loop; if the inbound landed but no reply comes
   back, the 24h session window is intact (just sent a message → in
   the window) so the path is freeform. Failure here points at the
   response consumer or the Twilio REST send — see the "Common
   failure modes" → "Outbound silent" entry.

> Tester opts **out** by sending `stop` to the sandbox number; the
> sandbox forgets the registration immediately and the next inbound
> from that phone will be rejected by Twilio (no webhook fires).

### Health checks (run in this order)

The order separates "public route is broken" from "verifier is
broken" from "downstream Kafka/consumer is broken" before the on-call
touches the response loop.

1. **Public reachability** — Twilio cannot reach the receiver.
   ```
   curl -fsS -o /dev/null -w "%{http_code}\n" \
     https://crm-staging.example.com/whatsapp/webhook -X POST
   ```
   Expected: `403` (no signature header → `missing_signature_header`).
   Anything other than 403 is a smoke-test failure — `404` means the
   ingress lost the route, `502/503` means the receiver pod is down,
   `200` means signature verification is fail-open and is a P1 page.

2. **Backend reachability inside the cluster** — separate the
   ingress from the receiver.
   ```
   kubectl -n crm-staging run curl-once --rm -it --restart=Never \
     --image=curlimages/curl -- \
     curl -fsS -X POST http://whatsapp-integration:8000/whatsapp/webhook -w "%{http_code}\n"
   ```
   Expected: `403`. If the in-cluster curl returns 403 but step 1
   does not, the ingress is the failure point (see the K8s
   `Ingress`/`HTTPRoute` for `/whatsapp/`).

3. **Signature verifier vocabulary** — confirm the receiver is
   tagging failures with the canonical 3-reason vocabulary the
   Grafana panel at T062 keys on.
   ```
   kubectl -n crm-staging logs -l app=whatsapp-integration --tail=200 \
     | jq -r 'select(.event=="whatsapp.webhook.security_violation") | .reason' \
     | sort | uniq -c
   ```
   Expected: only values from `{missing_signature_header,
   signature_mismatch, empty_auth_token}`. Any other reason value
   means the vocabulary drifted and the Loki alert query at T062
   will miss real failures — fix the receiver source, not the
   alert.

4. **Kafka topic health** — receiver verifies but downstream is
   lagging.
   ```
   kubectl -n crm-staging exec -it deploy/kafka-cli -- \
     kafka-topics.sh --bootstrap-server kafka:9092 \
     --describe --topic inbound.whatsapp
   ```
   Expected: 3 partitions, ISR ≥ 2.

5. **Consumer group lag** — same threshold as the webform path
   (page on `LAG > 500` sustained > 5 min, T039 alert window).
   ```
   kubectl -n crm-staging exec -it deploy/kafka-cli -- \
     kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
     --describe --group ingest-consumer
   ```

6. **DLQ depth** — Grafana metric
   `dlq_depth_total{topic="inbound.whatsapp.dlq"}`. Steady state 0.
   Climbing depth without a corresponding `whatsapp.webhook.verified`
   spike points at envelope drift; review the contract at
   `specs/001-phase3-integration/contracts/whatsapp-webhook.openapi.yaml`
   (T060) before draining.

7. **End-to-end synthetic** — fire one message from the sandbox
   tester phone and confirm the reply within 30 s. This is the same
   loop the T064 E2E test walks; run the E2E test from the operator
   workstation with `RUN_CHAOS=0 pytest
   tests/e2e/whatsapp/ingest.spec.py -k happy_path` if a tester
   phone is not handy.

### Common failure modes and mitigations

These are the five distinct rejection paths the receiver and
outbound sender emit, plus the two operational failures that most
often page on-call.

**Signature mismatch (`403 reason=signature_mismatch`)** — Twilio
posted a payload whose HMAC does not match either the primary or
the previous-cutover auth token. Three known causes:
1. The Twilio console URL drifted from the projected ingress URL
   (one character of difference breaks the signature — `http`
   vs `https`, trailing slash, percent-encoding). Compare:
   ```
   kubectl -n crm-staging exec -it deploy/whatsapp-integration -- \
     printenv WHATSAPP_PUBLIC_BASE_URL
   ```
   against the URL in the Twilio console (Sandbox settings →
   "When a message comes in").
2. The auth token rotated upstream and the projected mount has
   not yet refreshed. Force a reconcile:
   ```
   kubectl -n crm-staging annotate externalsecret whatsapp-integration \
     force-sync=$(date +%s) --overwrite
   ```
   Wait one reconcile interval (15 m) or send `SIGHUP` to the pod
   to skip the wait:
   ```
   kubectl -n crm-staging exec -it deploy/whatsapp-integration -- \
     kill -HUP 1
   ```
   Confirm the canonical reload log line:
   ```
   kubectl -n crm-staging logs -l app=whatsapp-integration --tail=20 \
     | jq 'select(.event=="whatsapp.signature.token_rotated")'
   ```
3. An attacker is replaying signed payloads to the public URL.
   This is benign because the dedup gate (T058) drops every
   replay after the first, but the security-event log lines are
   noisy — confirm with `kubectl logs ... | jq
   'select(.event=="whatsapp.dedup.duplicate")'` and escalate to
   security if the replay window is wider than the regular
   Twilio retry budget.

**Missing signature header (`403 reason=missing_signature_header`)** —
the request never carried `X-Twilio-Signature`. Either a third party
is scanning the public ingress (benign — return 403, log, move on)
or the ingress chain stripped the header (rare — confirm the
ingress allow-list). Do **not** soften the receiver to "tolerate
missing header" under any circumstance; that turns the channel
fail-open.

**Empty auth token (`403 reason=empty_auth_token`)** — the projected
secret mount is empty (the file exists but is zero-length, or the
ExternalSecret reconcile failed). Page immediately:
```
kubectl -n crm-staging describe externalsecret whatsapp-integration
kubectl -n crm-staging exec -it deploy/whatsapp-integration -- \
  cat /var/run/secrets/whatsapp-integration/TWILIO_AUTH_TOKEN | wc -c
```
Expected byte count is 32. Anything else means the upstream
`crm-phase3/whatsapp-integration/twilio-auth` record is malformed
in AWS Secrets Manager — fix the upstream first, then force a
reconcile + SIGHUP per the rotation runbook.

**Outbound silent (inbound landed, no reply)** — three classes:
1. The 24h session window expired and the response-consumer did
   not have a template SID configured. The receiver emits
   `event="whatsapp.outbound.suppressed"` with
   `reason="window_expired_no_template"` or
   `"no_prior_inbound_no_template"`. Confirm:
   ```
   kubectl -n crm-staging logs -l app=kafka-consumer --tail=200 \
     | jq 'select(.event=="whatsapp.outbound.suppressed")'
   ```
   Mitigation: configure an approved Twilio HSM SID on the
   response consumer's outbound config; do **not** disable the
   window guard.
2. Twilio REST `send_freeform` / `send_template` failed. The
   receiver re-raises after logging
   `event="whatsapp.outbound.send_failed"`; the broker
   redelivers and dedup short-circuits the second pass. If the
   failure persists, check the Twilio console "Programmable
   Messaging → Logs" for the rejection reason (most often: the
   HSM is not approved, the destination phone is on the
   opt-out list, or the rate limit was hit).
3. The response consumer crashed mid-handle and Kafka is
   redelivering. Look for `outbound.whatsapp` lag in
   `kafka-consumer-groups.sh --describe --group response-consumer`.

**Sandbox is paused** — Twilio sandboxes auto-pause if traffic is
> idle for 72 hours; sending the join code re-arms it. The pause
state is **not** observable from our metrics — if step 3 of the
sandbox onboarding flow times out and the join code is fresh, ask
the tester to send the join code a second time.

**MessageSid replay flood** — the same `MessageSid` posts twice
inside the dedup window. This is normal (Twilio retries on
network blips) and the dedup gate (T058) drops the second; the
canonical log line is `event="whatsapp.dedup.duplicate"`. A flood
> 5 % of total inbound is a regression — page on-call.

### Escalation

L1 → L2 if the documented mitigations have not cleared the issue
in 15 minutes, or if the WhatsApp signature-failure panel
(`reason=signature_mismatch`) is climbing without a known rotation
event in flight. L2 → architect for any "Twilio signing changed
algorithm" claim — verify against the contract at
`specs/001-phase3-integration/contracts/whatsapp-webhook.openapi.yaml`
(T060) before changing receiver logic. The 24h session-window
policy is **enforced by Meta**, not by our code; do not propose
bypassing it without legal sign-off.

### Related artefacts

| Component                      | Path                                                                                                                                      |
| ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Webhook receiver               | `services/whatsapp-integration/src/webhook.py` (T056)                                                                                     |
| Signature helper               | `services/whatsapp-integration/src/signature.py` (T057)                                                                                   |
| MessageSid dedup               | `services/whatsapp-integration/src/dedup.py` (T058)                                                                                       |
| Outbound sender (24h guard)    | `services/whatsapp-integration/src/outbound.py` (T059)                                                                                    |
| OpenAPI contract               | `specs/001-phase3-integration/contracts/whatsapp-webhook.openapi.yaml` (T060)                                                             |
| ExternalSecret + SIGHUP reload | `deployments/k8s/secrets/whatsapp-integration-externalsecret.yaml` + `services/whatsapp-integration/src/secret_reload.py` (T061)          |
| Dedup primitive                | `database/migrations/002_processed_messages.up.sql` (T037)                                                                                |
| Ingest consumer (shared)       | `services/kafka-consumer/src/ingest_consumer.py` (T036)                                                                                   |
| Response consumer              | `services/kafka-consumer/src/response_consumer.py` (T038)                                                                                 |
| Grafana WhatsApp panels        | `observability/grafana/dashboards/channel-health.json` (panels 11–13, T062)                                                               |
| E2E + chaos test               | `tests/e2e/whatsapp/ingest.spec.py` (T064)                                                                                                |
| Runbook section                | `docs/runbook.md#whatsapp` (this document, T063)                                                                                          |

---

## DLQ Handler

The Dead Letter Queue (DLQ) handler is a dedicated service that monitors and processes messages that have failed processing after exhausting retry attempts. It provides visibility into failures and enables manual replay or redaction.

```text
Kafka topic (*.dlq)
  └── DLQ handler service
        ├── Peek: inspect failed messages
        ├── Replay: reprocess messages
        └── Redact: permanently remove messages
```

**Purpose**: Ensure no messages are silently lost; provide operator tools for failure investigation and recovery.

### Health Checks

1. **DLQ depth monitoring** — check current depth across all DLQ topics.

   ```bash
   kubectl -n crm-staging exec -it deploy/kafka-cli -- \
     kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
     --describe --group dlq-handler
   ```

   Expected: `LAG` = 0 under steady state. Any non-zero lag indicates messages in DLQ.

2. **DLQ handler service health** — verify the handler pod is running.

   ```bash
   kubectl -n crm-staging get pods -l app=dlq-handler
   ```

   Expected: `Running` status with `1/1` ready.

3. **Grafana DLQ dashboard** — check the DLQ depth panel.

   Navigate to `phase3-channel-health` dashboard → DLQ Depth panel.
   Expected: all topics at 0 depth.

### Common Operations

#### Inspect Failed Messages

Use the `peek` command to view messages without removing them from the DLQ:

```bash
kubectl -n crm-staging exec -it deploy/dlq-handler -- \
  python -m services.dlq_handler.cli peek \
  --topic inbound.webform.dlq --limit 10
```

Output includes:
- `message_id`: unique identifier
- `correlation_id`: trace ID
- `error`: exception class that caused failure
- `retry_count`: number of attempts before DLQ
- `timestamp`: when message was parked

#### Replay Messages

After fixing the root cause, replay messages back to the original topic:

```bash
kubectl -n crm-staging exec -it deploy/dlq-handler -- \
  python -m services.dlq_handler.cli replay \
  --topic inbound.webform.dlq --max 100
```

**Safety**: Replay is idempotent due to `processed_messages` deduplication. Messages already processed will be skipped.

**Monitoring**: Watch consumer lag to confirm replay is being processed:

```bash
kubectl -n crm-staging exec -it deploy/kafka-cli -- \
  kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
  --describe --group ingest-consumer
```

#### Redact Messages

Permanently remove messages that cannot be processed (e.g., malformed schema, PII leak):

```bash
kubectl -n crm-staging exec -it deploy/dlq-handler -- \
  python -m services.dlq_handler.cli redact \
  --topic inbound.webform.dlq --message-id <message_id>
```

**Warning**: Redaction is permanent. Always `peek` first to confirm the message ID.

### Common Failure Modes

#### DLQ Depth Climbing

**Symptom**: DLQ depth > 0 and increasing over time.

**Causes**:
1. **Transient failures**: Database connection resets, OpenAI 5xx errors, network timeouts
2. **Structural failures**: Schema drift, malformed envelopes, missing required fields
3. **Configuration errors**: Missing environment variables, invalid credentials

**Mitigation**:

1. **Identify the failure pattern** — peek at recent messages:
   ```bash
   kubectl -n crm-staging exec -it deploy/dlq-handler -- \
     python -m services.dlq_handler.cli peek \
     --topic inbound.webform.dlq --limit 5
   ```

2. **Check error headers** — look for common exception classes:
   - `psycopg2.OperationalError`: Database connection issue
   - `openai.APIError`: OpenAI API failure
   - `ValidationError`: Schema validation failure
   - `KeyError`: Missing required field

3. **For transient failures** — replay after confirming root cause is resolved:
   ```bash
   # Verify database is healthy
   kubectl -n crm-staging exec -it deploy/postgres-0 -- \
     psql -U postgres -c "SELECT 1"
   
   # Replay messages
   kubectl -n crm-staging exec -it deploy/dlq-handler -- \
     python -m services.dlq_handler.cli replay \
     --topic inbound.webform.dlq --max 100
   ```

4. **For structural failures** — open incident, do NOT replay:
   - Document the failure pattern
   - Create a fix PR with schema migration or envelope update
   - Test fix in staging with synthetic messages
   - Replay after fix is deployed

#### DLQ Handler Pod Crashed

**Symptom**: `kubectl get pods -l app=dlq-handler` shows `CrashLoopBackOff`.

**Mitigation**:

1. **Check logs** for startup errors:
   ```bash
   kubectl -n crm-staging logs -l app=dlq-handler --tail=50
   ```

2. **Common causes**:
   - Missing Kafka connection: verify `KAFKA_BOOTSTRAP_SERVERS` env var
   - Missing database connection: verify `DB_CONNECTION_STRING` env var
   - Permission errors: verify ServiceAccount has required RBAC

3. **Restart the deployment**:
   ```bash
   kubectl -n crm-staging rollout restart deploy/dlq-handler
   ```

#### Alert Fatigue (False Positives)

**Symptom**: DLQ depth alerts fire frequently for expected failures.

**Mitigation**:

1. **Review alert thresholds** — current threshold is `dlq_depth > 0 for 5 minutes`.
2. **Adjust threshold** if baseline noise is higher (requires ADR).
3. **Add alert suppression** for known maintenance windows.

### Escalation

- **L1 → L2**: DLQ depth > 100 for > 15 minutes, or replay fails repeatedly
- **L2 → Architect**: Structural failures (schema drift, contract violations) that require code changes

### Related Artifacts

| Component           | Path                                                      |
| ------------------- | --------------------------------------------------------- |
| DLQ handler service | `services/dlq-handler/src/replayer.py` (T039)            |
| DLQ parker          | `services/dlq-handler/src/parker.py` (T039)              |
| CLI tool            | `services/dlq-handler/src/cli.py`                         |
| K8s manifests       | `deployments/k8s/base/dlq-handler/` (T041)               |
| Grafana DLQ panel   | `observability/grafana/dashboards/channel-health.json`   |
| Dedup table         | `database/migrations/002_processed_messages.up.sql`      |

---

## General Troubleshooting

### Cross-Channel Issues

#### Customer Identity Resolution Failures

**Symptom**: Same customer appears as multiple records across channels.

**Diagnosis**:
```sql
SELECT * FROM customer_identity_decisions 
WHERE decision = 'split_and_flag' 
ORDER BY created_at DESC LIMIT 10;
```

**Mitigation**: Review identity resolution rules in `customer_identity_rules` table. Ambiguous cases are expected and logged; silent merges are bugs.

#### Observability Stack Down

**Symptom**: Grafana/Prometheus/Tempo unreachable.

**Mitigation**:
```bash
kubectl -n monitoring get pods
kubectl -n monitoring logs -l app=prometheus --tail=50
kubectl -n monitoring rollout restart deploy/grafana
```

#### Secret Rotation Failures

**Symptom**: Auth failures spike after secret rotation.

**Diagnosis**:
```sql
SELECT * FROM secret_rotation_log 
ORDER BY rotated_at DESC LIMIT 5;
```

**Mitigation**: Verify ExternalSecret reconciliation and SIGHUP reload:
```bash
kubectl -n crm-staging describe externalsecret <secret-name>
kubectl -n crm-staging exec deploy/<service> -- kill -HUP 1
```

### Performance Degradation

#### High Latency (p95 > 3s)

**Diagnosis**:
- Check Grafana latency panels
- Query Prometheus: `histogram_quantile(0.95, rate(http_server_request_duration_seconds_bucket[5m]))`
- Check database connection pool: `SELECT count(*) FROM pg_stat_activity;`

**Mitigation**:
- Scale up replicas if CPU/memory constrained
- Check for slow queries in database logs
- Verify HPA is configured and scaling

#### Consumer Lag Climbing

**Diagnosis**:
```bash
kubectl -n crm-staging exec -it deploy/kafka-cli -- \
  kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
  --describe --group <consumer-group>
```

**Mitigation**:
- Scale consumer replicas: `kubectl scale deploy/<consumer> --replicas=5`
- Check for processing errors in consumer logs
- Verify Kafka broker health

### Security Incidents

#### Webhook Signature Failures Spike

**Symptom**: High rate of `signature_mismatch` or `missing_signature_header` events.

**Diagnosis**:
```bash
kubectl -n crm-staging logs -l app=<integration> --tail=200 | \
  jq 'select(.event | contains("security_violation"))'
```

**Mitigation**:
- Verify webhook URL matches configured endpoint
- Check for token rotation events
- Review IP addresses for potential attack patterns
- Rate limit suspicious IPs at ingress level

#### PII Access Anomalies

**Symptom**: Unusual patterns in PII access audit log.

**Diagnosis**:
```sql
SELECT actor, COUNT(*) as access_count 
FROM pii_access_log 
WHERE timestamp > NOW() - INTERVAL '1 hour' 
GROUP BY actor 
ORDER BY access_count DESC;
```

**Mitigation**:
- Investigate high-volume actors
- Verify legitimate business purpose
- Escalate to security team if suspicious

---

## Appendix: Quick Reference

### Key Metrics (Prometheus)

```promql
# Availability
sum(rate(http_server_requests_total{status=~"5.."}[5m])) / sum(rate(http_server_requests_total[5m]))

# Latency (p95)
histogram_quantile(0.95, rate(http_server_request_duration_seconds_bucket[5m]))

# Consumer Lag
sum(kafka_consumer_lag{group="ingest-consumer"})

# DLQ Depth
sum(kafka_topic_partition_current_offset{topic=~".*\\.dlq"})

# Circuit Breaker State
circuit_breaker_state{service="agents",target="openai"}
```

### Key Log Queries (Loki)

```logql
# Security violations
{app=~".*-integration"} |= "security_violation" | json

# DLQ events
{app="dlq-handler"} |= "dlq" | json

# Auth failures
{app="api"} | json | status="401"

# Secret rotation
{app=~".*"} |= "token_rotated" | json
```

### Emergency Contacts

- **On-call Engineer**: PagerDuty rotation
- **Security Team**: security@example.com
- **Database Team**: dba@example.com
- **Platform Team**: platform@example.com

### Useful Links

- Grafana: https://grafana.crm-staging.example.com
- Prometheus: https://prometheus.crm-staging.example.com
- Tempo: https://tempo.crm-staging.example.com
- Loki: https://loki.crm-staging.example.com
- Runbook (this doc): `docs/runbook.md`
- On-call Playbook: `docs/oncall-playbook.md`
- Compliance Checklist: `docs/compliance-self-review.md`

