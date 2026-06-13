"""
Migration verification harness for T006–T010.

Connects to a disposable PostgreSQL 15 instance, applies each up migration,
asserts the documented structure + append-only trigger behaviour, then
applies the down migration and asserts cleanup.

Produces a per-migration PASS/FAIL report on stdout.

This script is a verification tool. It is NOT imported by services.
"""
from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

import psycopg2
from psycopg2 import errors as pg_errors

MIG_DIR = Path(__file__).resolve().parents[1] / "database" / "migrations"
DSN = "host=127.0.0.1 port=55432 user=postgres password=test dbname=migtest"

REPORT: list[tuple[str, str, str]] = []  # (migration, check, status)


def record(mig: str, check: str, ok: bool, detail: str = "") -> None:
    status = "PASS" if ok else "FAIL"
    if detail and not ok:
        status = f"FAIL ({detail})"
    REPORT.append((mig, check, status))
    print(f"[{status}] {mig} :: {check}" + (f" -- {detail}" if detail and not ok else ""))


def run_sql(cur, path: Path) -> None:
    cur.execute(path.read_text(encoding="utf-8"))


def exists_table(cur, name: str) -> bool:
    cur.execute(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema='public' AND table_name=%s",
        (name,),
    )
    return cur.fetchone() is not None


def exists_index(cur, name: str) -> bool:
    cur.execute("SELECT 1 FROM pg_indexes WHERE schemaname='public' AND indexname=%s", (name,))
    return cur.fetchone() is not None


def exists_trigger(cur, name: str) -> bool:
    cur.execute("SELECT 1 FROM pg_trigger WHERE tgname=%s AND NOT tgisinternal", (name,))
    return cur.fetchone() is not None


def exists_function(cur, name: str) -> bool:
    cur.execute("SELECT 1 FROM pg_proc WHERE proname=%s", (name,))
    return cur.fetchone() is not None


def pk_columns(cur, table: str) -> list[str]:
    cur.execute(
        """
        SELECT a.attname
        FROM pg_index i
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
        WHERE i.indrelid = %s::regclass AND i.indisprimary
        ORDER BY a.attnum
        """,
        (f"public.{table}",),
    )
    return [r[0] for r in cur.fetchall()]


def verify_t006(conn) -> None:
    mig = "T006 processed_messages"
    with conn.cursor() as cur:
        run_sql(cur, MIG_DIR / "002_processed_messages.up.sql")
        conn.commit()

        record(mig, "table exists", exists_table(cur, "processed_messages"))
        record(mig, "PK = (message_id)", pk_columns(cur, "processed_messages") == ["message_id"])
        record(mig, "index first_seen_at", exists_index(cur, "idx_processed_messages_first_seen_at"))
        record(mig, "index correlation_id", exists_index(cur, "idx_processed_messages_correlation_id"))

        # CHECK constraint on channel
        mid = str(uuid.uuid4())
        cid = str(uuid.uuid4())
        try:
            cur.execute(
                "INSERT INTO processed_messages (message_id, channel, correlation_id) "
                "VALUES (%s, 'invalid_channel', %s)",
                (mid, cid),
            )
            conn.rollback()
            record(mig, "channel CHECK rejects invalid value", False, "insert succeeded")
        except pg_errors.CheckViolation:
            conn.rollback()
            record(mig, "channel CHECK rejects invalid value", True)

        # valid insert + idempotency (PK conflict on replay)
        cur.execute(
            "INSERT INTO processed_messages (message_id, channel, correlation_id) "
            "VALUES (%s, 'email', %s)",
            (mid, cid),
        )
        conn.commit()
        try:
            cur.execute(
                "INSERT INTO processed_messages (message_id, channel, correlation_id) "
                "VALUES (%s, 'email', %s)",
                (mid, cid),
            )
            conn.rollback()
            record(mig, "PK prevents duplicate replay", False, "no UniqueViolation")
        except pg_errors.UniqueViolation:
            conn.rollback()
            record(mig, "PK prevents duplicate replay", True)

        # down
        run_sql(cur, MIG_DIR / "002_processed_messages.down.sql")
        conn.commit()
        record(mig, "down removes table", not exists_table(cur, "processed_messages"))
        record(mig, "down removes idx first_seen_at", not exists_index(cur, "idx_processed_messages_first_seen_at"))


def verify_t007(conn) -> None:
    mig = "T007 gmail_checkpoints"
    with conn.cursor() as cur:
        run_sql(cur, MIG_DIR / "003_gmail_checkpoints.up.sql")
        conn.commit()

        record(mig, "table exists", exists_table(cur, "gmail_checkpoints"))
        record(mig, "PK = (mailbox)", pk_columns(cur, "gmail_checkpoints") == ["mailbox"])

        cur.execute(
            "INSERT INTO gmail_checkpoints (mailbox, history_id) VALUES (%s, %s)",
            ("ops@example.com", 12345),
        )
        conn.commit()
        cur.execute(
            "UPDATE gmail_checkpoints SET history_id = %s, updated_at = now() WHERE mailbox=%s",
            (12346, "ops@example.com"),
        )
        conn.commit()
        cur.execute("SELECT history_id FROM gmail_checkpoints WHERE mailbox='ops@example.com'")
        record(mig, "checkpoint updates in-place", cur.fetchone()[0] == 12346)

        run_sql(cur, MIG_DIR / "003_gmail_checkpoints.down.sql")
        conn.commit()
        record(mig, "down removes table", not exists_table(cur, "gmail_checkpoints"))


def verify_t008(conn) -> None:
    mig = "T008 secret_rotation_log"
    with conn.cursor() as cur:
        run_sql(cur, MIG_DIR / "004_secret_rotation_log.up.sql")
        conn.commit()

        record(mig, "table exists", exists_table(cur, "secret_rotation_log"))
        record(mig, "index secret_name", exists_index(cur, "idx_secret_rotation_log_secret_name"))
        record(mig, "index rotated_at", exists_index(cur, "idx_secret_rotation_log_rotated_at"))
        record(mig, "trigger present", exists_trigger(cur, "trg_secret_rotation_log_no_update"))
        record(mig, "reject function present", exists_function(cur, "reject_mutation_secret_rotation_log"))

        cur.execute(
            "INSERT INTO secret_rotation_log (secret_name, rotated_by, version_before, version_after) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            ("openai/api_key", "eso-rotator", "v1", "v2"),
        )
        rid = cur.fetchone()[0]
        conn.commit()
        record(mig, "INSERT succeeds", rid is not None)

        # UPDATE must raise
        try:
            cur.execute("UPDATE secret_rotation_log SET notes='tamper' WHERE id=%s", (rid,))
            conn.rollback()
            record(mig, "UPDATE blocked", False, "no RaiseException")
        except pg_errors.RaiseException:
            conn.rollback()
            record(mig, "UPDATE blocked", True)

        # DELETE must raise
        try:
            cur.execute("DELETE FROM secret_rotation_log WHERE id=%s", (rid,))
            conn.rollback()
            record(mig, "DELETE blocked", False, "no RaiseException")
        except pg_errors.RaiseException:
            conn.rollback()
            record(mig, "DELETE blocked", True)

        run_sql(cur, MIG_DIR / "004_secret_rotation_log.down.sql")
        conn.commit()
        record(mig, "down removes table", not exists_table(cur, "secret_rotation_log"))
        record(mig, "down removes function", not exists_function(cur, "reject_mutation_secret_rotation_log"))


def verify_t009(conn) -> None:
    mig = "T009 pii_access_log"
    with conn.cursor() as cur:
        run_sql(cur, MIG_DIR / "005_pii_access_log.up.sql")
        conn.commit()

        record(mig, "table exists", exists_table(cur, "pii_access_log"))
        record(mig, "index customer_id", exists_index(cur, "idx_pii_access_log_customer_id"))
        record(mig, "index accessed_at", exists_index(cur, "idx_pii_access_log_accessed_at"))
        record(mig, "index correlation_id", exists_index(cur, "idx_pii_access_log_correlation_id"))
        record(mig, "trigger present", exists_trigger(cur, "trg_pii_access_log_no_update"))

        cid = str(uuid.uuid4())
        corr = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO pii_access_log (actor, customer_id, purpose, correlation_id) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            ("service:api", cid, "agent-read", corr),
        )
        rid = cur.fetchone()[0]
        conn.commit()
        record(mig, "INSERT succeeds", rid is not None)

        try:
            cur.execute("UPDATE pii_access_log SET purpose='x' WHERE id=%s", (rid,))
            conn.rollback()
            record(mig, "UPDATE blocked", False, "no RaiseException")
        except pg_errors.RaiseException:
            conn.rollback()
            record(mig, "UPDATE blocked", True)

        try:
            cur.execute("DELETE FROM pii_access_log WHERE id=%s", (rid,))
            conn.rollback()
            record(mig, "DELETE blocked", False, "no RaiseException")
        except pg_errors.RaiseException:
            conn.rollback()
            record(mig, "DELETE blocked", True)

        run_sql(cur, MIG_DIR / "005_pii_access_log.down.sql")
        conn.commit()
        record(mig, "down removes table", not exists_table(cur, "pii_access_log"))


def verify_t010(conn) -> None:
    mig = "T010 customer_identity_resolution"
    with conn.cursor() as cur:
        run_sql(cur, MIG_DIR / "006_customer_identity_resolution.up.sql")
        conn.commit()

        record(mig, "rules table exists", exists_table(cur, "customer_identity_rules"))
        record(mig, "decisions table exists", exists_table(cur, "customer_identity_decisions"))
        record(
            mig,
            "decisions PK = (id)",
            pk_columns(cur, "customer_identity_decisions") == ["id"],
        )
        record(mig, "trigger on decisions", exists_trigger(cur, "trg_cid_decisions_no_update"))

        # rules table is MUTABLE — UPDATE must succeed
        cur.execute(
            "INSERT INTO customer_identity_rules (rule_name, description, weight) "
            "VALUES (%s, %s, %s)",
            ("exact_email", "exact email match", 100),
        )
        conn.commit()
        cur.execute(
            "UPDATE customer_identity_rules SET enabled=FALSE WHERE rule_name='exact_email'"
        )
        conn.commit()
        cur.execute("SELECT enabled FROM customer_identity_rules WHERE rule_name='exact_email'")
        record(mig, "rules table is MUTABLE", cur.fetchone()[0] is False)

        # decisions: CHECK constraint on decision
        corr = str(uuid.uuid4())
        try:
            cur.execute(
                "INSERT INTO customer_identity_decisions (correlation_id, decision) "
                "VALUES (%s, %s)",
                (corr, "bogus"),
            )
            conn.rollback()
            record(mig, "decision CHECK rejects bogus value", False, "insert succeeded")
        except pg_errors.CheckViolation:
            conn.rollback()
            record(mig, "decision CHECK rejects bogus value", True)

        # valid decision with BYTEA candidate_email
        cur.execute(
            "INSERT INTO customer_identity_decisions "
            "(correlation_id, candidate_email, decision, rule_fired) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (corr, b"\x01\x02\x03encrypted", "match", "exact_email"),
        )
        did = cur.fetchone()[0]
        conn.commit()
        record(mig, "decisions INSERT succeeds (BYTEA PII)", did is not None)

        try:
            cur.execute("UPDATE customer_identity_decisions SET notes='x' WHERE id=%s", (did,))
            conn.rollback()
            record(mig, "decisions UPDATE blocked", False, "no RaiseException")
        except pg_errors.RaiseException:
            conn.rollback()
            record(mig, "decisions UPDATE blocked", True)

        try:
            cur.execute("DELETE FROM customer_identity_decisions WHERE id=%s", (did,))
            conn.rollback()
            record(mig, "decisions DELETE blocked", False, "no RaiseException")
        except pg_errors.RaiseException:
            conn.rollback()
            record(mig, "decisions DELETE blocked", True)

        run_sql(cur, MIG_DIR / "006_customer_identity_resolution.down.sql")
        conn.commit()
        record(mig, "down removes decisions", not exists_table(cur, "customer_identity_decisions"))
        record(mig, "down removes rules", not exists_table(cur, "customer_identity_rules"))


def main() -> int:
    # wait for readiness
    last_err: Exception | None = None
    for _ in range(30):
        try:
            conn = psycopg2.connect(DSN)
            break
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(1)
    else:
        print(f"could not connect: {last_err}", file=sys.stderr)
        return 2

    try:
        verify_t006(conn)
        verify_t007(conn)
        verify_t008(conn)
        verify_t009(conn)
        verify_t010(conn)
    finally:
        conn.close()

    print("\n=== SUMMARY ===")
    by_mig: dict[str, list[tuple[str, str]]] = {}
    for mig, check, status in REPORT:
        by_mig.setdefault(mig, []).append((check, status))
    failed = 0
    for mig, rows in by_mig.items():
        fails = [r for r in rows if not r[1].startswith("PASS")]
        print(f"{mig}: {len(rows)-len(fails)}/{len(rows)} PASS" + (f" -- {len(fails)} FAIL" if fails else ""))
        failed += len(fails)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
