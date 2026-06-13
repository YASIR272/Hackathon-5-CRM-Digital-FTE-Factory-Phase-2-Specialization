# External Accounts — Verification Plan (T003)

**Status:** ⏳ **PENDING** — no external credentials available in the agent sandbox. Acceptance criterion (all three accounts respond to a documented smoke ping) is **not yet met**. Fill in the Results sections below from a workstation that has the credentials.

## Accounts under verification

| # | Provider | Purpose (Phase 3) | Credential source |
|---|---|---|---|
| 1 | Google Workspace + Pub/Sub | Gmail US1 inbound via push (T045–T048) | OAuth refresh token in ExternalSecret `gmail-oauth` |
| 2 | Twilio Sandbox | WhatsApp US2 inbound/outbound (T058–T063) | Account SID + auth token in ExternalSecret `twilio` |
| 3 | OpenAI | Agent LLM calls (shared across US1/2/3/4) | API key in ExternalSecret `openai`; 24h budget headroom per constitution |

## 1. Google Workspace support mailbox + Pub/Sub topic

### Smoke ping

```bash
# A) Confirm the OAuth token resolves a profile
curl -s -H "Authorization: Bearer $GMAIL_ACCESS_TOKEN" \
  https://gmail.googleapis.com/gmail/v1/users/me/profile

# B) Confirm the Pub/Sub topic exists and we have publish permission
gcloud pubsub topics describe projects/<project-id>/topics/gmail-inbound
gcloud pubsub topics publish projects/<project-id>/topics/gmail-inbound \
  --message='{"smoke":"phase3-t003"}'

# C) Confirm a subscription is wired to deliver to the Phase 3 push endpoint
gcloud pubsub subscriptions describe projects/<project-id>/subscriptions/gmail-inbound-push
```

### Expected

- (A) HTTP 200 with `emailAddress` for the support mailbox.
- (B) `messageIds: [...]` echoed back.
- (C) `pushConfig.pushEndpoint` equals the planned `https://<staging>/gmail/push` URL (or a placeholder to be updated at T046).

### Results

- [ ] (A) Profile fetched — emailAddress: `<PENDING>`
- [ ] (B) Publish messageId: `<PENDING>`
- [ ] (C) Subscription pushEndpoint: `<PENDING>`
- **Overall:** ⏳ PENDING

---

## 2. Twilio Sandbox number + keyword

### Smoke ping

```bash
# A) Confirm account + sandbox number are valid
curl -s -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
  "https://api.twilio.com/2010-04-01/Accounts/$TWILIO_ACCOUNT_SID.json" \
  | jq '.friendly_name, .status'

# B) Confirm the Sandbox is configured for WhatsApp (look up the join keyword)
curl -s -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN" \
  "https://messaging.twilio.com/v1/Services" | jq '.services[] | {sid, friendly_name}'

# C) Send the test message from a registered device
#    (From your personal WhatsApp, send "join <sandbox-keyword>" to the sandbox number
#    documented in the Twilio console, then a follow-up "phase3 t003 smoke".)
```

### Expected

- (A) `"active"` status and friendly name matches the expected account.
- (B) A service entry named `Twilio Sandbox for WhatsApp` (or similar) is listed.
- (C) Inbound webhook fires at the configured URL (check Twilio debugger for 200 response).

### Results

- [ ] (A) Account status: `<PENDING>`
- [ ] (B) Sandbox service SID: `<PENDING>`
- [ ] (C) Sandbox keyword used: `<PENDING>` / webhook response code: `<PENDING>`
- **Overall:** ⏳ PENDING

---

## 3. OpenAI API key (24h budget headroom)

### Smoke ping

```bash
# A) Confirm the key authenticates
curl -s https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  | jq '.data[0].id'

# B) Confirm a cheap completion actually returns tokens
curl -s https://api.openai.com/v1/chat/completions \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
        "model": "gpt-4o-mini",
        "messages": [{"role":"user","content":"reply with OK"}],
        "max_tokens": 5
      }' \
  | jq '.choices[0].message.content, .usage'

# C) Confirm 24h spend headroom — check the dashboard manually:
#    https://platform.openai.com/usage
#    Per constitution: remaining daily budget must cover the expected
#    24h gate cost (conservative estimate: ~$40/day for staging).
```

### Expected

- (A) A model ID echoed back (e.g. `gpt-4o-mini`).
- (B) `OK` (or similar) with `usage.total_tokens <= ~15`.
- (C) Remaining daily budget ≥ planned 24h consumption with ≥ 30% headroom.

### Results

- [ ] (A) Model listed: `<PENDING>`
- [ ] (B) Response text: `<PENDING>` / tokens used: `<PENDING>`
- [ ] (C) Budget headroom (USD): `<PENDING>` / date checked: `<PENDING>`
- **Overall:** ⏳ PENDING

---

## Acceptance checklist

- [ ] Google: profile fetch + Pub/Sub publish + push subscription verified
- [ ] Twilio: account active + sandbox service present + test message round-tripped
- [ ] OpenAI: key auth + live completion + 24h budget headroom confirmed

When all three are verified, flip this file's status from **PENDING** → **VERIFIED** and record the verification date and operator.

## Why this is a plan-only doc

The agent sandbox running /sp.implement has no access to these external services or their credentials. Fabricating "success" results would violate the constitution's authoritative-source mandate (§Core Guarantees). The plan above encodes exactly what the operator must run; results are filled in verbatim from that run.

## Related tasks

- **T014** — External Secrets Operator install (pre-requisite for resolving credentials inside cluster)
- **T021** — ExternalSecret CRDs per service (consumes the creds verified here)
- **T045 / T058** — Gmail OAuth flow / Twilio webhook (uses the credentials verified here)
