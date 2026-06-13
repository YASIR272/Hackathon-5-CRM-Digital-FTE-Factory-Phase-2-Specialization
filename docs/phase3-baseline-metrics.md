# Phase 3 — Baseline Test Metrics (T001)

Snapshot of the Phase 2 → Phase 3 starting test suite, captured per tasks.md T001.

## Run metadata

| Field | Value |
|---|---|
| Timestamp | 2026-04-21 (local) |
| Commit | `a9cfd194c22fa4608104e9769c80cc451275ecb4` |
| Commit subject | Add project README with overview, tech stack, and setup instructions |
| Branch | `main` |
| Platform | Windows 10 Pro / Python 3.14.3 / pytest 9.0.2 / pluggy 1.6.0 |
| Plugins detected | anyio-4.12.1 |
| Command | `python -m pytest -q` |

## Results

| Metric | Value |
|---|---|
| Pytest exit code | `0` (acceptance criterion met) |
| Total tests collected | **12** |
| Passed | 0 |
| Failed | 0 |
| **Skipped** | **12** (100%) |
| Errors | 0 |
| Flaky tests observed | **none** (single-run baseline; no re-run performed) |
| Wall-clock | ~0.67–1.07 s |

### Raw tail of `pytest -q`

```
ssssssssssss                                                             [100%]
12 skipped in 1.07s
```

## Coverage

| Metric | Value |
|---|---|
| `pytest-cov` installed | **No** (`pip show pytest-cov` → not found) |
| Coverage % | **N/A** — coverage tool not wired into the project yet |
| Action to enable | Add `pytest-cov` to a test requirements file and record coverage here on next baseline refresh. Likely part of tasks.md T027 (CI pytest gate). |

## Collected tests (all skipped)

All 12 tests are Phase 2 placeholders that call `pytest.skip("Not implemented yet")` at the top of their bodies. They exist to establish channel-shape but do not exercise code yet.

```
tests/e2e/test_email_e2e.py::TestEmailChannelE2E
    ├─ test_inbound_email_creates_ticket            SKIPPED
    ├─ test_email_response_sent_back                SKIPPED
    ├─ test_email_thread_continuity                 SKIPPED
    └─ test_email_with_attachments                  SKIPPED

tests/e2e/test_webform_e2e.py::TestWebFormChannelE2E
    ├─ test_form_submission_creates_ticket          SKIPPED
    ├─ test_form_response_returned                  SKIPPED
    ├─ test_form_csrf_protection                    SKIPPED
    └─ test_form_rate_limiting                      SKIPPED

tests/e2e/test_whatsapp_e2e.py::TestWhatsAppChannelE2E
    ├─ test_inbound_whatsapp_creates_ticket         SKIPPED
    ├─ test_whatsapp_response_sent_back             SKIPPED
    ├─ test_whatsapp_webhook_signature_verification SKIPPED
    └─ test_whatsapp_conversation_continuity        SKIPPED
```

## Interpretation

- **Acceptance (pytest exit 0)** — MET.
- **Baseline for Phase 3** — the starting suite executes no real assertions. Any green run from Phase 3 onward will need to add executing tests, not just preserve the skip count. Monitor the **skip-to-pass ratio** as the primary regression signal: skipped count should trend down, passed count up, as Phase 3 sub-phases land.
- **Flaky list** — empty by construction (skips can't be flaky). Rebuild this section after the first real tests land.

## Follow-ups (not part of T001 acceptance)

1. Wire `pytest-cov` into a shared dev-requirements file; refresh this document with a real coverage %.
2. Establish a second baseline after tasks.md T034 (webform integration tests) so the skip-to-pass ratio shift is measurable.
3. Add a nightly job re-running the suite 3× to detect flakes once real tests are in place.
