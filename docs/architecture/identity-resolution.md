# Identity Resolution — Architecture (T015)

Authoritative reference for how Phase 3 services attach an inbound signal
(a Gmail message, WhatsApp message, or web-form submission) to an existing
customer record — or explicitly refuse to attach it.

**Implementation**: [`services/_shared/identity/resolver.py`](../../services/_shared/identity/resolver.py)
**Tests**: [`services/_shared/tests/test_resolver.py`](../../services/_shared/tests/test_resolver.py) (26 cases)
**Schema**: migrations [`006_customer_identity_resolution.up.sql`](../../database/migrations/006_customer_identity_resolution.up.sql) (rules + append-only `decisions` audit table — T010)
**PHRs**: 014 (implementation) · 015 (this doc)

Audience: backend engineers, security reviewers, incident responders.

---

## 1. Design principles

1. **Deterministic** — identical `(signal, candidates)` input MUST produce identical output across all invocations, regardless of candidate ordering or input whitespace/case. This is a compliance requirement, not a convenience; see §6.
2. **Conservative by default** — when the system cannot prove a unique match, it refuses to merge and returns `split_and_flag` with a machine-readable reason. Silent merges create GDPR Article 5(1)(d) "accuracy" violations and are never permitted.
3. **Explicit result contract** — every outcome is one of two statuses with a frozen reason code. No free-text, no nulls-on-success.
4. **No PII leaks in logs** — decisions are logged via the T012 PII redactor; only `customer_id`, reason code, and correlation ID cross process boundaries in cleartext.
5. **Additive-only** — the resolver never mutates customer records. Merges, splits, and corrections are executed by a separate workflow that reads `decisions`.

---

## 2. Resolution rules (strict priority order)

| # | Rule                       | Inputs needed           | Outcome on unique match      |
|---|----------------------------|-------------------------|------------------------------|
| 1 | **Verified email (exact)** | `signal_email`          | `resolved`                   |
| 2 | **Phone fallback (exact)** | `signal_phone`          | `resolved`                   |
| 3 | **Missing identifiers**    | (neither provided)      | `split_and_flag: no_identifiers` |

### Rule 1 — Verified email (exact match)

The signal's email is normalised (trim whitespace, lowercase) and compared
against each candidate's `emails` set (which contains only **verified** emails).

- Exactly one candidate matches → **`resolved`** to that `customer_id`.
- More than one candidate matches → **`split_and_flag: multiple_email_matches`** with both candidate IDs returned.
- Zero candidates match exactly **but** at least one candidate's verified email is within Damerau-Levenshtein distance ≤ `typo_distance` (default **2**) of the signal → **`split_and_flag: email_typo_near_match`** (§3.2).
- Zero matches of any kind → rule 2 is attempted next.

A customer can own **any number of verified emails**. Matching any one of them is sufficient — there is no "primary" email distinction at the resolution layer.

### Rule 2 — Phone fallback (exact match)

Reached only if rule 1 did not produce a `resolved` or a typo flag.
The signal's phone is normalised (strip non-digit characters except a leading `+`) and compared to each candidate's `phone`.

- Exactly one candidate matches → **`resolved`** to that `customer_id`.
- More than one candidate matches → **`split_and_flag: shared_household_phone`** (§3.1).
- Zero matches → **`split_and_flag: no_candidate_match`**.

### Rule 3 — Missing identifiers

Signal has neither email nor phone after normalisation → **`split_and_flag: no_identifiers`**.
The caller is responsible for routing this to the new-customer workflow; the resolver refuses to guess.

### Cross-rule conflict

If rule 1 matches exactly one candidate (call it *A*) but rule 2 would have matched a *different* candidate (*B*), the combined result is **`split_and_flag: email_phone_conflict`** with both IDs returned. This is the only case where rule 1 produces a flag after finding a unique email match; see §3.4.

---

## 3. Edge case handling

### 3.1 `shared_household_phone`

**Trigger**: signal provides only a phone (no email, or email did not match anyone), and two or more existing customers own the same phone number.

**Rationale**: family lines, small-business shared desk phones, re-issued mobile numbers. Merging two distinct customers because they share a phone is a severe data-quality incident.

**Result**: `ResolutionResult(status=SPLIT_AND_FLAG, reason="shared_household_phone", candidates=(c1, c2, ...))`.

**Downstream action**: the ingest pipeline writes an audit entry to `customer_identity_decisions` (T010) and either routes the message to a human triage queue or responds asking for an email address, depending on channel policy (see the channel go-live docs for T031+).

### 3.2 `email_typo_near_match`

**Trigger**: signal email has no exact match but is within Damerau-Levenshtein distance ≤ 2 of an existing customer's verified email. The distance metric counts insertions, deletions, substitutions, **and adjacent transpositions** — so `alice@example.com` vs `alcie@example.com` is distance 1.

**Rationale**: typos on web forms and WhatsApp are common. Auto-merging would connect two distinct customers; ignoring the signal would mask a likely self-service customer who mistyped their own address. Flagging is the only safe middle path.

**Result**: `ResolutionResult(status=SPLIT_AND_FLAG, reason="email_typo_near_match", candidates=(c_nearmatch,))`.

**Tunable**: `IdentityResolver(typo_distance=N)`. Setting `typo_distance=0` disables the flag entirely (near-miss becomes `no_candidate_match`). Negative values are rejected at construction time.

### 3.3 `multiple_email_matches`

**Trigger**: the signal email is present in the verified-email set of two or more existing customers. This is a data-integrity anomaly — the verified-email uniqueness constraint should have prevented it — but the resolver refuses to paper over it.

**Rationale**: an email owned by two customers indicates either a corrupted backfill, a race in the verification flow, or a historical duplicate that survived deduplication. Merging either candidate without human review would be wrong in at least half the cases.

**Result**: `ResolutionResult(status=SPLIT_AND_FLAG, reason="multiple_email_matches", candidates=(c1, c2, ...))`.

**Downstream action**: triggers a P2 data-integrity ticket via the decisions table; blocks attachment for the affected signal.

### 3.4 `email_phone_conflict`

**Trigger**: rule 1 produces a unique email match for customer *A*, but the signal's phone exactly matches a *different* customer *B* (or multiple customers, none of whom is *A*).

**Rationale**: classic account-stitching ambiguity. Either *A* has just updated their phone and the database hasn't caught up, or the signal is from a device/mailbox that has been passed between real people. Either way, we do not get to pick.

**Result**: `ResolutionResult(status=SPLIT_AND_FLAG, reason="email_phone_conflict", candidates=sorted({A, B, ...}))`.

**Note**: if rule 1 matches *A* and rule 2 *also* matches *A* (and nobody else), the system resolves cleanly to *A*. The conflict only fires when the email-match and phone-match sets intersect to the empty set.

### 3.5 `no_identifiers`

**Trigger**: signal provides neither a non-empty email nor a non-empty phone after normalisation.

**Rationale**: we cannot attach a customer to a record with zero identifiers. Creating one would produce an orphan customer row.

**Result**: `ResolutionResult(status=SPLIT_AND_FLAG, reason="no_identifiers", customer_id=None, candidates=())`.

### 3.6 `no_candidate_match`

**Trigger**: signal provides at least one identifier, but no candidate matches by email, by phone, or by typo-near-miss.

**Rationale**: this is the expected outcome for a first-time customer. The upstream ingest service creates a new customer record via the dedicated new-customer workflow and retries the message.

**Result**: `ResolutionResult(status=SPLIT_AND_FLAG, reason="no_candidate_match", customer_id=None, candidates=())`.

This reason shares the `split_and_flag` status with the ambiguity cases because the treatment is the same: **never auto-merge, always involve an explicit decision**. The "decision" here is "create new customer" and is executed downstream.

---

## 4. Status enum and return contract

```python
class ResolutionStatus(str, Enum):
    RESOLVED       = "resolved"
    SPLIT_AND_FLAG = "split_and_flag"
```

| Status           | Meaning                                                                                  | `customer_id` | `reason`                | `candidates`                    |
|------------------|------------------------------------------------------------------------------------------|---------------|-------------------------|---------------------------------|
| `resolved`       | Exactly one existing customer is provably the owner of the signal.                       | set           | `None`                  | empty                            |
| `split_and_flag` | The system cannot safely attach the signal to a single customer. Human/workflow decides. | `None`        | one of the 6 reason codes above | all candidates that could plausibly match (empty for `no_identifiers` and `no_candidate_match`) |

> There is deliberately **no** `no_match` status distinct from `split_and_flag`. From the caller's perspective, "I don't know" and "I suspect but can't commit" require the same follow-up: write to `decisions`, do not mutate customer state. Collapsing them reduces branching in every caller.

The return value is a **frozen dataclass** (`ResolutionResult`) — attempting to mutate any field raises at runtime. `ResolutionResult.is_resolved` is a convenience boolean equivalent to `status is ResolutionStatus.RESOLVED`.

---

## 5. Decision flow (text diagram)

```
                  ┌────────────────────────────────┐
                  │   resolve(signal, candidates)  │
                  └────────────────┬───────────────┘
                                   │
                 normalise(email), normalise(phone)
                                   │
                 ┌─────────────────┴─────────────────┐
                 │ email is None AND phone is None?  │
                 └──────────┬────────────────┬───────┘
                           yes              no
                            │                │
             split_and_flag │                │
             reason=no_id   │                ▼
                            │   ┌──────────────────────────┐
                            │   │ Rule 1: exact email match│
                            │   │ count verified-email hits│
                            │   └────┬───────────┬─────────┘
                            │        │           │
                            │     >1 hit      ==1 hit ──────► also check phone matches
                            │        │           │                       │
                            │        ▼           │            phone hits another cust?
                            │ split_and_flag     │                       │
                            │ multiple_email_    │                 yes ──┘
                            │ matches            │                  │
                            │                    ▼                  ▼
                            │          resolved(customer)   split_and_flag
                            │                               email_phone_conflict
                            │
                            │   0 exact hits:
                            │        │
                            │        ▼
                            │   any near-miss within
                            │   Damerau-Leven ≤ typo_distance?
                            │        │
                            │  yes ──┴────► split_and_flag: email_typo_near_match
                            │        │
                            │        no (or email is None)
                            │        │
                            │        ▼
                            │   ┌──────────────────────────┐
                            │   │ Rule 2: exact phone match│
                            │   └────┬───────────┬─────────┘
                            │        │           │
                            │     >1 hit      ==1 hit
                            │        │           │
                            │        ▼           ▼
                            │ split_and_flag  resolved(customer)
                            │ shared_household_
                            │ phone
                            │
                            │   0 hits:
                            │        │
                            │        ▼
                            │   split_and_flag
                            │   no_candidate_match
```

---

## 6. Audit and compliance

### 6.1 Persistence — `customer_identity_decisions` (migration T010)

Every resolver invocation that has observable business effect MUST write one row to `customer_identity_decisions` (append-only; `UPDATE`/`DELETE` are rejected by the trigger installed by migration `006_customer_identity_resolution`).

Row shape (abbreviated; see migration for the full schema):

| Column             | Source                                                          |
|--------------------|-----------------------------------------------------------------|
| `correlation_id`   | The incoming message's `correlation_id`                         |
| `channel`          | `gmail` \| `whatsapp` \| `webform`                              |
| `signal_email_enc` | Encrypted via pgcrypto (BYTEA); plaintext never stored          |
| `signal_phone_enc` | Encrypted via pgcrypto (BYTEA)                                  |
| `decision`         | `ResolutionStatus.value` (`resolved` or `split_and_flag`)       |
| `reason`           | NULL when `resolved`; one of the 6 codes when `split_and_flag`  |
| `resolved_customer_id` | NULL when `split_and_flag`; the `customer_id` when `resolved` |
| `candidate_customer_ids` | Sorted array; empty when `resolved`                       |
| `resolver_version` | Static constant in the resolver module                          |
| `decided_at`       | `NOW()`                                                         |

The `CHECK (decision IN ('resolved','split_and_flag'))` constraint on this table mirrors the `ResolutionStatus` enum. A migration must accompany any enum change.

### 6.2 Log redaction

Log lines emitted around a resolver call MUST pass through the T012 redactor
(`services/_shared/logging/redactor.py`) before leaving the process. Only
`customer_id`, `reason`, `candidates` (IDs only), and `correlation_id` are
safe for cleartext logging. Raw email addresses and phone numbers are never
written to stdout, Loki, or any downstream log store.

### 6.3 Why determinism is a compliance requirement, not a nice-to-have

- **GDPR Article 22** ("automated individual decision-making"): a support message being auto-routed to customer *A* vs customer *B* is a decision with legal/similar effect. An auditor asking "why was this message attached to *A*?" must receive a reproducible answer. Non-determinism — e.g. tie-breaking by insertion order, by hash randomisation, or by clock — makes that question unanswerable after the fact.
- **GDPR Article 5(1)(d)** (data accuracy): silent merges create records that conflate two data subjects. The resolver's `split_and_flag`-by-default posture is the structural guarantee against this.
- **SOC 2 CC7.2** (monitoring + audit evidence): the append-only `decisions` table is the audit evidence; determinism is what lets a replay of the stored `(signal, candidates)` snapshot reproduce the decision a year later.
- **Replay safety for incident response**: if a production incident produces a suspect attachment, re-running the resolver against the archived candidates set must produce the same decision. Candidate-ordering stability (§3 — inputs are sorted before being compared) is what enables this.

---

## 7. Examples

All examples assume the default resolver (`typo_distance=2`). `c1`, `c2`, `c3` are existing customers.

### 7.1 Clean resolve by email

```python
candidates = [
    IdentityCandidate("c1", emails=frozenset({"alice@example.com"})),
    IdentityCandidate("c2", emails=frozenset({"bob@example.com"})),
]
resolve(signal_email="Alice@Example.COM", signal_phone=None, candidates=candidates)
# → ResolutionResult(status=RESOLVED, customer_id="c1")
```

### 7.2 Phone fallback when no email provided

```python
candidates = [
    IdentityCandidate("c1", phone="+15555550100"),
    IdentityCandidate("c2", phone="+15555550200"),
]
resolve(signal_email=None, signal_phone="+1 (555) 555-0100", candidates=candidates)
# → ResolutionResult(status=RESOLVED, customer_id="c1")
```

### 7.3 Shared household phone

```python
candidates = [
    IdentityCandidate("c1", phone="+15555550100"),
    IdentityCandidate("c2", phone="+15555550100"),
]
resolve(signal_email=None, signal_phone="+15555550100", candidates=candidates)
# → ResolutionResult(status=SPLIT_AND_FLAG,
#                    reason="shared_household_phone",
#                    candidates=("c1", "c2"))
```

### 7.4 Typo — flagged, NOT merged

```python
candidates = [IdentityCandidate("c1", emails=frozenset({"alice@example.com"}))]
resolve(signal_email="alicce@example.com", signal_phone=None, candidates=candidates)
# → ResolutionResult(status=SPLIT_AND_FLAG,
#                    reason="email_typo_near_match",
#                    candidates=("c1",))
```

### 7.5 Email/phone conflict

```python
candidates = [
    IdentityCandidate("c1", emails=frozenset({"alice@example.com"}), phone="+15555550100"),
    IdentityCandidate("c2", phone="+15555550200"),
]
resolve(
    signal_email="alice@example.com",
    signal_phone="+15555550200",
    candidates=candidates,
)
# → ResolutionResult(status=SPLIT_AND_FLAG,
#                    reason="email_phone_conflict",
#                    candidates=("c1", "c2"))
```

### 7.6 No identifiers

```python
resolve(signal_email=None, signal_phone=None, candidates=[...])
# → ResolutionResult(status=SPLIT_AND_FLAG, reason="no_identifiers")
```

### 7.7 First-time customer

```python
resolve(signal_email="new@customer.io", signal_phone=None, candidates=[...])
# → ResolutionResult(status=SPLIT_AND_FLAG, reason="no_candidate_match")
# Upstream ingest creates a new customer record and retries.
```

---

## 8. Why ambiguous cases never auto-merge

The resolver is the single choke-point between "we received a message from somebody" and "we updated customer *X*'s record". A false-positive attachment corrupts the customer record in at least three ways simultaneously:

1. **Data-quality corruption**: customer *X* now appears to have interactions they never had (and customer *Y*'s interactions vanish into *X*).
2. **Access-control corruption**: PII-redacted responses generated for *X* may now be delivered to an email/phone owned by *Y*, causing a real PII disclosure.
3. **Audit-trail corruption**: the `decisions` table records a merge that, if wrong, we cannot cleanly reverse — the derived rows (interactions, tickets, agent context) have already been written.

By contrast, a false `split_and_flag` is a **reversible** data-quality issue: the flagged record sits in a triage queue, a human reviews it, the resolver is called again with a corrected candidate set, and the decision proceeds. The cost is latency on the minority of ambiguous messages; the benefit is a structural guarantee against the three corruption classes above.

This is the core reason the system exposes only two statuses (`resolved` / `split_and_flag`) with no auto-merge middle ground.

---

## 9. Change control

- Any new reason code requires (a) a resolver patch, (b) a new `CHECK`-constraint migration on `customer_identity_decisions.reason`, (c) a unit test asserting the new trigger condition, and (d) an update to §3 of this doc.
- Any change to the rule priority order (§2) requires an ADR and a sign-off from both Engineering and Security.
- `typo_distance` can be tuned per-deployment via config, but the default **MUST** remain ≤ 2 — higher distances produce too many false typo flags on common corporate-domain emails and degrade the operator's ability to triage the queue.

---

## 10. Reviewers

- **Engineering**: verify that §2 matches the code in `services/_shared/identity/resolver.py` line-for-line, that §4 matches the `ResolutionStatus` and `ResolutionResult` definitions, and that §7 examples match the tests in `test_resolver.py`.
- **Security**: verify §6.1 audit-row completeness against your SIEM pipeline requirements, §6.2 PII-redaction invariants, and §6.3 regulatory tie-ins.

Sign-off recorded in the T015 row of `specs/001-phase3-integration/tasks.md`.
