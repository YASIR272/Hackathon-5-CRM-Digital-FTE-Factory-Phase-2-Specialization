# Compliance Self-Review Checklist: Phase 3 Integration

**Purpose**: Verify compliance with security, privacy, and data protection requirements before the 24-hour multi-channel chaos gate (M6).

**Reviewer**: _________________________ (Security Reviewer)  
**Date**: _________________________  
**Phase**: Phase 3 — Integration  
**Spec Reference**: `specs/001-phase3-integration/spec.md`

---

## Instructions

This checklist validates that Phase 3 implementation meets all compliance requirements specified in FR-014, FR-015, and related security controls. Each item must be verified and checked off before the 24-hour gate begins.

**Verification Methods**:
- ✅ **PASS**: Requirement verified and meets specification
- ⚠️ **PARTIAL**: Requirement partially met, with documented gaps
- ❌ **FAIL**: Requirement not met, blocks gate
- 🔍 **MANUAL**: Requires manual verification (not automated)

---

## 1. PII Access Audit Log (FR-014)

### 1.1 Database Schema

- [ ] ✅ `pii_access_log` table exists in production database
- [ ] ✅ Table has required columns: `timestamp`, `actor`, `customer_id`, `purpose`, `correlation_id`
- [ ] ✅ Table is append-only (INSERT-only trigger rejects UPDATE/DELETE)
- [ ] ✅ Indexes exist on `customer_id` and `timestamp` for efficient queries

**Verification Command**:
```sql
\d pii_access_log
SELECT * FROM pg_trigger WHERE tgname LIKE '%pii_access_log%';
```

**Evidence**: _______________________________________________________

---

### 1.2 Audit Logging Implementation

- [ ] ✅ All PII read operations log to `pii_access_log` table
- [ ] ✅ Logs include: who accessed (actor), what (customer_id), why (purpose), when (timestamp)
- [ ] ✅ Correlation IDs link audit entries to request traces
- [ ] ✅ No PII values are logged (only customer_id references)

**Verification Method**: Query `pii_access_log` for recent entries and verify format

**Verification Command**:
```sql
SELECT * FROM pii_access_log ORDER BY timestamp DESC LIMIT 10;
```

**Evidence**: _______________________________________________________

---

### 1.3 Audit Log Retention

- [ ] ✅ Audit logs are retained for minimum 90 days (configurable)
- [ ] ✅ Retention policy documented in `docs/runbook.md`
- [ ] ✅ Automated cleanup job exists (if retention < forever)

**Verification Method**: Check retention policy configuration

**Evidence**: _______________________________________________________

---

## 2. PII Encryption at Rest (FR-014)

### 2.1 Database Encryption

- [ ] ✅ `pgcrypto` extension is enabled in production database
- [ ] ✅ Encrypted columns exist in `customers` table (e.g., `email_encrypted`, `phone_encrypted`)
- [ ] ✅ Encryption keys are stored in external secret store (not in database)
- [ ] ✅ Key rotation procedure documented in `docs/runbook.md`

**Verification Command**:
```sql
SELECT * FROM pg_extension WHERE extname = 'pgcrypto';
\d customers
```

**Evidence**: _______________________________________________________

---

### 2.2 Encryption Implementation

- [ ] ✅ All PII fields are encrypted using `pgcrypto` functions
- [ ] ✅ Plaintext PII is never stored in database (only encrypted values)
- [ ] ✅ Application code decrypts PII only when necessary
- [ ] ✅ Decrypted PII is never logged or cached

**Verification Method**: Inspect database schema and application code

**Evidence**: _______________________________________________________

---

### 2.3 Encryption Key Management

- [ ] ✅ Encryption keys are stored in External Secrets Operator (ESO)
- [ ] ✅ Keys are rotated on a defined schedule (documented)
- [ ] ✅ Key rotation does not break existing encrypted data
- [ ] ✅ Access to encryption keys is restricted (RBAC)

**Verification Method**: Check ESO configuration and key rotation logs

**Evidence**: _______________________________________________________

---

## 3. Customer Deletion SLA (FR-015)

### 3.1 Deletion Request Handling

- [ ] ✅ System accepts customer deletion requests via API endpoint
- [ ] ✅ Deletion requests are logged with timestamp
- [ ] ✅ Deletion SLA is 30 days from request
- [ ] ✅ Automated job processes deletion requests

**Verification Method**: Test deletion request API and check job configuration

**Verification Command**:
```bash
curl -X POST /api/customers/{id}/delete-request
```

**Evidence**: _______________________________________________________

---

### 3.2 Deletion Scope

- [ ] ✅ Deletion removes all customer PII from `customers` table
- [ ] ✅ Deletion removes all customer interactions from `interactions` table
- [ ] ✅ Deletion removes all customer memory from `customer_memory` table
- [ ] ✅ Deletion removes all customer tickets from `tickets` table
- [ ] ✅ Audit logs are retained (anonymized customer_id only)

**Verification Method**: Execute test deletion and verify data removal

**Evidence**: _______________________________________________________

---

### 3.3 Deletion Verification

- [ ] ✅ Automated tests verify deletion completeness
- [ ] ✅ Deletion job logs success/failure per customer
- [ ] ✅ Failed deletions trigger alerts
- [ ] ✅ Deletion confirmation is sent to customer (if email available)

**Verification Method**: Review deletion job logs and test results

**Evidence**: _______________________________________________________

---

## 4. Identity Resolution Audit (T010)

### 4.1 Identity Resolution Rules

- [ ] ✅ `customer_identity_rules` table exists with deterministic rules
- [ ] ✅ Rules are documented and version-controlled
- [ ] ✅ Ambiguous matches trigger `split_and_flag` decision
- [ ] ✅ No silent merges of ambiguous identities

**Verification Command**:
```sql
SELECT * FROM customer_identity_rules;
```

**Evidence**: _______________________________________________________

---

### 4.2 Identity Resolution Audit

- [ ] ✅ `customer_identity_decisions` table exists (append-only)
- [ ] ✅ All identity resolution decisions are logged
- [ ] ✅ Audit includes: customer_ids, decision, rule_fired, timestamp
- [ ] ✅ Audit logs are queryable for compliance review

**Verification Command**:
```sql
SELECT * FROM customer_identity_decisions ORDER BY created_at DESC LIMIT 10;
```

**Evidence**: _______________________________________________________

---

## 5. Secret Rotation Audit (T008)

### 5.1 Secret Rotation Log

- [ ] ✅ `secret_rotation_log` table exists (append-only)
- [ ] ✅ All secret rotations are logged with timestamp
- [ ] ✅ Logs include: secret_name, rotated_at, rotated_by
- [ ] ✅ Failed rotations are logged and alerted

**Verification Command**:
```sql
SELECT * FROM secret_rotation_log ORDER BY rotated_at DESC LIMIT 10;
```

**Evidence**: _______________________________________________________

---

### 5.2 Secret Rotation Process

- [ ] ✅ Secrets are rotated on a defined schedule (documented)
- [ ] ✅ Rotation does not cause service disruption (SIGHUP reload)
- [ ] ✅ Rotation is tested in chaos scenarios (T076)
- [ ] ✅ Emergency rotation procedure documented in runbook

**Verification Method**: Review rotation schedule and chaos test results

**Evidence**: _______________________________________________________

---

## 6. Security Controls

### 6.1 Webhook Signature Verification

- [ ] ✅ All inbound webhooks verify signatures (Gmail, WhatsApp)
- [ ] ✅ Invalid signatures are rejected with 403 status
- [ ] ✅ Signature failures are logged to security audit log
- [ ] ✅ Rate limiting prevents signature brute-force attacks

**Verification Method**: Test webhook with invalid signature

**Verification Command**:
```bash
curl -X POST /api/webhooks/whatsapp -H "X-Twilio-Signature: invalid" -d '{}'
```

**Evidence**: _______________________________________________________

---

### 6.2 Authentication and Authorization

- [ ] ✅ All API endpoints require authentication (except public webhooks)
- [ ] ✅ OAuth tokens are stored encrypted
- [ ] ✅ API tokens are rotated on schedule
- [ ] ✅ Failed authentication attempts are logged and rate-limited

**Verification Method**: Test API endpoints without authentication

**Evidence**: _______________________________________________________

---

### 6.3 Network Security

- [ ] ✅ NetworkPolicies enforce default-deny in Kubernetes
- [ ] ✅ Only required ports are exposed (ingress rules)
- [ ] ✅ Internal services are not publicly accessible
- [ ] ✅ TLS/mTLS is enforced for all external communication

**Verification Command**:
```bash
kubectl get networkpolicies -n crm-staging
```

**Evidence**: _______________________________________________________

---

## 7. Data Minimization and Retention

### 7.1 Data Collection

- [ ] ✅ Only necessary PII is collected (email, phone, name)
- [ ] ✅ No sensitive data is collected unnecessarily
- [ ] ✅ Data collection purpose is documented
- [ ] ✅ Customers can request data export (GDPR right to access)

**Verification Method**: Review data schema and API contracts

**Evidence**: _______________________________________________________

---

### 7.2 Data Retention

- [ ] ✅ Retention policy is documented (default: 2 years)
- [ ] ✅ Automated cleanup job removes expired data
- [ ] ✅ Audit logs are retained longer than operational data
- [ ] ✅ Retention policy is configurable per customer (if required)

**Verification Method**: Check retention policy configuration

**Evidence**: _______________________________________________________

---

## 8. Observability and Monitoring

### 8.1 Security Monitoring

- [ ] ✅ Security events are logged (signature failures, auth failures)
- [ ] ✅ Alerts fire for suspicious activity (rate limit breaches, etc.)
- [ ] ✅ Security logs are retained for minimum 90 days
- [ ] ✅ Security dashboard exists in Grafana

**Verification Method**: Check Grafana for security dashboard

**Evidence**: _______________________________________________________

---

### 8.2 Compliance Monitoring

- [ ] ✅ PII access is monitored and alerted on anomalies
- [ ] ✅ Deletion SLA compliance is tracked
- [ ] ✅ Encryption key rotation is monitored
- [ ] ✅ Compliance metrics are included in scorecard (T078)

**Verification Method**: Review scorecard output for compliance metrics

**Evidence**: _______________________________________________________

---

## 9. Documentation and Training

### 9.1 Documentation

- [ ] ✅ Compliance requirements documented in `docs/runbook.md`
- [ ] ✅ Data handling procedures documented
- [ ] ✅ Incident response procedures documented
- [ ] ✅ Privacy policy references Phase 3 capabilities

**Verification Method**: Review documentation completeness

**Evidence**: _______________________________________________________

---

### 9.2 Training and Awareness

- [ ] ✅ Engineering team trained on PII handling
- [ ] ✅ On-call team trained on security incident response
- [ ] ✅ Compliance requirements communicated to all stakeholders
- [ ] 🔍 **MANUAL**: Security awareness training completed

**Verification Method**: Training records and acknowledgments

**Evidence**: _______________________________________________________

---

## 10. Testing and Validation

### 10.1 Automated Tests

- [ ] ✅ Unit tests cover PII encryption/decryption
- [ ] ✅ Integration tests verify audit logging
- [ ] ✅ E2E tests verify deletion workflow
- [ ] ✅ Chaos tests verify security controls under failure

**Verification Method**: Review test coverage reports

**Evidence**: _______________________________________________________

---

### 10.2 Manual Verification

- [ ] 🔍 **MANUAL**: Security reviewer has inspected code for PII handling
- [ ] 🔍 **MANUAL**: Security reviewer has verified encryption implementation
- [ ] 🔍 **MANUAL**: Security reviewer has tested deletion workflow
- [ ] 🔍 **MANUAL**: Security reviewer has reviewed audit logs

**Verification Method**: Security code review and manual testing

**Evidence**: _______________________________________________________

---

## Summary

**Total Items**: 60  
**Passed**: _____ / 60  
**Partial**: _____ / 60  
**Failed**: _____ / 60  
**Manual**: _____ / 60

**Overall Status**: ⬜ PASS | ⬜ PARTIAL | ⬜ FAIL

**Blockers** (if any):
_______________________________________________________________________
_______________________________________________________________________
_______________________________________________________________________

**Recommendations**:
_______________________________________________________________________
_______________________________________________________________________
_______________________________________________________________________

---

## Sign-Off

**Security Reviewer**: _________________________  
**Signature**: _________________________  
**Date**: _________________________

**Notes**:
_______________________________________________________________________
_______________________________________________________________________
_______________________________________________________________________

---

## Appendix: Compliance References

### Functional Requirements (from spec.md)

- **FR-014**: PII access audit log — all reads of customer PII must be logged with actor, purpose, and correlation ID
- **FR-015**: Customer deletion SLA — system must honor deletion request within 30 days, removing all PII

### Success Criteria (from spec.md)

- **SC-017**: PII encrypted at rest (pgcrypto)
- **SC-018**: Secret rotation with zero auth failures

### Database Migrations

- **T008**: `secret_rotation_log` (append-only audit)
- **T009**: `pii_access_log` (append-only audit)
- **T010**: `customer_identity_resolution` (rules + audit)
- **T011**: `customers_pii_encryption` (pgcrypto encryption)

### Related Documentation

- `docs/runbook.md` — Operational procedures
- `docs/oncall-playbook.md` — Incident response
- `specs/001-phase3-integration/spec.md` — Full specification
- `history/adr/001-external-secret-store.md` — Secret management architecture
