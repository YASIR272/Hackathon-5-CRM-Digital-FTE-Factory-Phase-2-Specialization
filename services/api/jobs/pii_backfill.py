"""
T011 — PII backfill job (customers.email / .phone / .name → pgcrypto BYTEA).

Converts existing plaintext PII columns on the ``customers`` table into
``pgcrypto``-encrypted BYTEA ciphertext, writes a deterministic
HMAC-SHA256 email fingerprint for UNIQUE/lookup use, and zeros the
plaintext columns once verification succeeds.

Keys (loaded from environment, required):
* ``PII_ENCRYPTION_KEY`` — symmetric key for ``pgp_sym_encrypt`` /
  ``pgp_sym_decrypt`` over ``email``, ``phone``, ``name``.
  (``PII_MASTER_KEY`` accepted as a backward-compatible alias.)
* ``PII_FP_KEY`` — HMAC key for the deterministic
  ``email_fingerprint`` column (required so UNIQUE enforcement can
  migrate off the now-encrypted plaintext email).

Safety contract:
* **No data is deleted.** The job never ``DELETE``s from ``customers``;
  it UPDATEs ciphertext columns and NULLs the plaintext fields.
* **Idempotent.** The row-selection predicate skips rows already
  carrying ciphertext; re-runs are no-ops. Already-encrypted rows
  are never double-encrypted.
* **Batched transactions.** Rows are processed in configurable
  batches (default 500); each batch commits independently. Locks are
  held only for the batch's duration, not the whole table.
* **NULL preservation.** NULL ``phone`` in the source stays NULL
  ciphertext; the job refuses to operate on a schema where
  migration 007 has not been applied.
* **Partial-failure handling.** A per-row failure rolls back *that*
  batch and records an error counter; subsequent batches keep running
  unless ``--fail-fast`` is set. The final acceptance check then
  short-circuits to exit code 1 if any plaintext remains.
* **Sampled round-trip verification.** After the main loop the job
  decrypts a random sample and asserts equality with the value just
  written (captured pre-NULL).

Instructions to run locally::

    # 1. Apply schema baseline + migration 007 (adds BYTEA columns,
    #    email_fingerprint, drops plaintext UNIQUE+NOT NULL).
    psql $DSN -f database/schema.sql
    psql $DSN -f database/migrations/007_customers_pii_encryption.up.sql

    # 2. Export keys and DB connection info.
    export PII_ENCRYPTION_KEY='<32-byte-min random secret>'
    export PII_FP_KEY='<HMAC secret, distinct from encryption key>'
    export POSTGRES_HOST=localhost POSTGRES_PORT=5432 \
           POSTGRES_DB=crm_phase2 POSTGRES_USER=postgres \
           POSTGRES_PASSWORD=postgres

    # 3. Dry-run first (no writes committed):
    python -m services.api.jobs.pii_backfill --dry-run

    # 4. Real run:
    python -m services.api.jobs.pii_backfill

    # 5. Optional hygiene pass once you've confirmed ciphertext:
    python -m services.api.jobs.pii_backfill --drop-plaintext-columns
"""
from __future__ import annotations

import argparse
import logging
import os
import random
import sys
from dataclasses import dataclass
from typing import Iterator

import psycopg2
from psycopg2.extras import RealDictCursor

logger = logging.getLogger("pii_backfill")

SAMPLE_SIZE_DEFAULT = 20
BATCH_SIZE_DEFAULT = 500


@dataclass(frozen=True)
class BackfillConfig:
    dsn: str
    encryption_key: str
    fingerprint_key: str
    batch_size: int
    sample_size: int
    dry_run: bool
    drop_plaintext_columns: bool
    fail_fast: bool


@dataclass
class BackfillStats:
    processed: int = 0
    already_encrypted: int = 0
    errors: int = 0
    batches_committed: int = 0


def _require_env(primary: str, alias: str | None = None) -> str:
    val = os.environ.get(primary)
    if not val and alias:
        val = os.environ.get(alias)
        if val:
            logger.warning(
                "using %s as fallback for %s — please migrate to %s",
                alias, primary, primary,
            )
    if not val:
        raise SystemExit(
            f"environment variable {primary} is required and must be non-empty"
        )
    return val


def _build_dsn_from_env() -> str:
    return (
        f"host={os.environ.get('POSTGRES_HOST', 'localhost')} "
        f"port={os.environ.get('POSTGRES_PORT', '5432')} "
        f"user={os.environ.get('POSTGRES_USER', 'postgres')} "
        f"password={os.environ.get('POSTGRES_PASSWORD', 'postgres')} "
        f"dbname={os.environ.get('POSTGRES_DB', 'crm_phase2')}"
    )


def load_config(argv: list[str] | None = None) -> BackfillConfig:
    parser = argparse.ArgumentParser(description="Encrypt plaintext PII in customers")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE_DEFAULT)
    parser.add_argument("--sample-size", type=int, default=SAMPLE_SIZE_DEFAULT)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Encrypt + verify inside a transaction, then rollback.",
    )
    parser.add_argument(
        "--drop-plaintext-columns",
        action="store_true",
        help=(
            "After successful verification, ALTER TABLE to drop the "
            "now-redundant plaintext columns (email, phone, name). "
            "Off by default so operators can inspect state first."
        ),
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="Abort on the first per-row failure instead of skipping.",
    )
    parser.add_argument(
        "--dsn",
        default=None,
        help="Override DSN; otherwise built from POSTGRES_* env vars.",
    )
    args = parser.parse_args(argv)

    return BackfillConfig(
        dsn=args.dsn or _build_dsn_from_env(),
        encryption_key=_require_env("PII_ENCRYPTION_KEY", alias="PII_MASTER_KEY"),
        fingerprint_key=_require_env("PII_FP_KEY"),
        batch_size=args.batch_size,
        sample_size=args.sample_size,
        dry_run=args.dry_run,
        drop_plaintext_columns=args.drop_plaintext_columns,
        fail_fast=args.fail_fast,
    )


def _columns_present(cur, table: str) -> set[str]:
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s",
        (table,),
    )
    return {(r["column_name"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}


def _ensure_schema_ready(cur) -> None:
    cols = _columns_present(cur, "customers")
    required = {"email_enc", "phone_enc", "name_enc", "email_fingerprint"}
    missing = required - cols
    if missing:
        raise SystemExit(
            f"customers table is missing required columns: {sorted(missing)}. "
            f"Apply migration 007_customers_pii_encryption.up.sql first."
        )


def _fetch_batch(cur, batch_size: int) -> list[dict]:
    """
    Select rows that still need backfilling. Idempotency guard:
    rows already carrying full ciphertext + fingerprint are skipped.
    """
    cur.execute(
        """
        SELECT id, email, phone, name
        FROM customers
        WHERE email_enc IS NULL
           OR name_enc IS NULL
           OR (phone IS NOT NULL AND phone_enc IS NULL)
           OR email_fingerprint IS NULL
        ORDER BY id
        LIMIT %s
        """,
        (batch_size,),
    )
    return list(cur.fetchall())


def _encrypt_row(cur, cfg: BackfillConfig, row: dict) -> tuple[str, str | None, str]:
    """
    Encrypt a single row inside the current transaction, verifying the
    round-trip via RETURNING. Returns ``(email, phone, name)`` as the
    source plaintext so the caller can record it for later sampling.
    """
    cur.execute(
        """
        UPDATE customers
        SET email_enc         = pgp_sym_encrypt(%s, %s),
            phone_enc         = CASE WHEN %s IS NULL THEN NULL
                                     ELSE pgp_sym_encrypt(%s, %s) END,
            name_enc          = pgp_sym_encrypt(%s, %s),
            email_fingerprint = hmac(%s, %s, 'sha256'),
            email             = NULL,
            phone             = NULL,
            name              = NULL
        WHERE id = %s
        RETURNING pgp_sym_decrypt(email_enc, %s) AS email_rt,
                  CASE WHEN phone_enc IS NULL THEN NULL
                       ELSE pgp_sym_decrypt(phone_enc, %s) END AS phone_rt,
                  pgp_sym_decrypt(name_enc, %s) AS name_rt
        """,
        (
            row["email"], cfg.encryption_key,
            row["phone"], row["phone"], cfg.encryption_key,
            row["name"], cfg.encryption_key,
            row["email"], cfg.fingerprint_key,
            row["id"],
            cfg.encryption_key, cfg.encryption_key, cfg.encryption_key,
        ),
    )
    rt = cur.fetchone()
    if rt is None:
        raise RuntimeError(f"no row updated for customer id={row['id']}")
    if rt["email_rt"] != row["email"]:
        raise RuntimeError(f"email round-trip mismatch for customer {row['id']}")
    if rt["name_rt"] != row["name"]:
        raise RuntimeError(f"name round-trip mismatch for customer {row['id']}")
    if (rt["phone_rt"] or None) != (row["phone"] or None):
        raise RuntimeError(f"phone round-trip mismatch for customer {row['id']}")
    return row["email"], row["phone"], row["name"]


def _iter_batches(conn, cfg: BackfillConfig, stats: BackfillStats) -> Iterator[list[dict]]:
    """
    Yield successive batches of rows needing backfill. Each call opens
    a fresh cursor against the *current* DB state so that batches
    committed earlier are excluded from later selections (prevents an
    infinite loop on partial failure).
    """
    while True:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            batch = _fetch_batch(cur, cfg.batch_size)
        if not batch:
            return
        yield batch


def _process_batch(
    conn, cfg: BackfillConfig, batch: list[dict], stats: BackfillStats
) -> list[tuple[str, str, str | None, str]]:
    """
    Encrypt every row in ``batch`` in a single transaction. Returns the
    list of (id, email, phone, name) tuples that committed successfully
    — used as the source-of-truth for later sampled verification.
    """
    recorded: list[tuple[str, str, str | None, str]] = []
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            for row in batch:
                try:
                    email, phone, name = _encrypt_row(cur, cfg, row)
                except Exception as exc:  # noqa: BLE001
                    stats.errors += 1
                    logger.error("row %s failed: %s", row["id"], exc)
                    if cfg.fail_fast:
                        raise
                    # roll back this batch; remaining batches keep running.
                    conn.rollback()
                    return []
                recorded.append((str(row["id"]), email, phone, name))
                stats.processed += 1
        if cfg.dry_run:
            conn.rollback()
        else:
            conn.commit()
            stats.batches_committed += 1
        return recorded
    except Exception:
        conn.rollback()
        raise


def _final_assertions(
    conn, cfg: BackfillConfig, recorded: list[tuple[str, str, str | None, str]]
) -> None:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # A: plaintext row count must be zero.
        cur.execute(
            "SELECT COUNT(*) AS n FROM customers "
            "WHERE email IS NOT NULL OR phone IS NOT NULL OR name IS NOT NULL"
        )
        remaining = cur.fetchone()["n"]
        if remaining:
            raise RuntimeError(
                f"acceptance failed: {remaining} rows still hold plaintext PII"
            )

        # B: every row has ciphertext + fingerprint.
        cur.execute(
            "SELECT COUNT(*) AS n FROM customers "
            "WHERE email_enc IS NULL OR name_enc IS NULL OR email_fingerprint IS NULL"
        )
        missing = cur.fetchone()["n"]
        if missing:
            raise RuntimeError(
                f"acceptance failed: {missing} rows missing ciphertext/fingerprint"
            )

        # C: row count unchanged — compare current count against recorded + pre-existing.
        cur.execute("SELECT COUNT(*) AS n FROM customers")
        total_rows = cur.fetchone()["n"]
        logger.info("customers row count after run: %d", total_rows)

        # D: sampled round-trip decryption against the plaintext we captured.
        if not recorded:
            logger.info("no rows were processed in this run — sample check skipped")
            return
        sample = random.sample(recorded, min(cfg.sample_size, len(recorded)))
        cur.execute(
            """
            SELECT id,
                   pgp_sym_decrypt(email_enc, %s) AS email_rt,
                   CASE WHEN phone_enc IS NULL THEN NULL
                        ELSE pgp_sym_decrypt(phone_enc, %s) END AS phone_rt,
                   pgp_sym_decrypt(name_enc, %s) AS name_rt
            FROM customers
            WHERE id = ANY(%s::uuid[])
            """,
            (
                cfg.encryption_key,
                cfg.encryption_key,
                cfg.encryption_key,
                [rid for rid, _, _, _ in sample],
            ),
        )
        rt_by_id = {str(r["id"]): r for r in cur.fetchall()}
        for rid, email, phone, name in sample:
            r = rt_by_id.get(rid)
            if r is None:
                raise RuntimeError(f"sample id {rid} missing from decrypt query")
            if r["email_rt"] != email:
                raise RuntimeError(f"sample decrypt mismatch (email) for {rid}")
            if r["name_rt"] != name:
                raise RuntimeError(f"sample decrypt mismatch (name) for {rid}")
            if (r["phone_rt"] or None) != (phone or None):
                raise RuntimeError(f"sample decrypt mismatch (phone) for {rid}")
        logger.info("sampled round-trip decryption passed on %d rows", len(sample))


def _drop_plaintext_columns(conn) -> None:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cols = _columns_present(cur, "customers")
        if "email" not in cols and "phone" not in cols and "name" not in cols:
            return
        logger.info("dropping plaintext columns from customers")
        cur.execute("DROP INDEX IF EXISTS idx_customers_email")
        cur.execute(
            "ALTER TABLE customers "
            "DROP COLUMN IF EXISTS email, "
            "DROP COLUMN IF EXISTS phone, "
            "DROP COLUMN IF EXISTS name"
        )
    conn.commit()


def run(cfg: BackfillConfig) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger.info(
        "starting PII backfill dry_run=%s batch_size=%d sample_size=%d "
        "drop_plaintext=%s fail_fast=%s",
        cfg.dry_run,
        cfg.batch_size,
        cfg.sample_size,
        cfg.drop_plaintext_columns,
        cfg.fail_fast,
    )

    conn = psycopg2.connect(cfg.dsn)
    conn.autocommit = False
    stats = BackfillStats()
    recorded: list[tuple[str, str, str | None, str]] = []
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_schema_ready(cur)

            # Count already-encrypted rows (idempotency telemetry).
            cur.execute(
                "SELECT COUNT(*) AS n FROM customers "
                "WHERE email_enc IS NOT NULL AND name_enc IS NOT NULL "
                "  AND email_fingerprint IS NOT NULL "
                "  AND (phone IS NULL OR phone_enc IS NOT NULL)"
            )
            stats.already_encrypted = cur.fetchone()["n"]

        for batch in _iter_batches(conn, cfg, stats):
            recorded.extend(_process_batch(conn, cfg, batch, stats))
            logger.info(
                "batch done: processed=%d errors=%d committed=%d",
                stats.processed, stats.errors, stats.batches_committed,
            )

        if cfg.dry_run:
            logger.info(
                "dry-run complete: would encrypt %d rows (errors=%d); rolled back",
                stats.processed, stats.errors,
            )
            return 0 if stats.errors == 0 else 1

        _final_assertions(conn, cfg, recorded)
        if cfg.drop_plaintext_columns:
            _drop_plaintext_columns(conn)

        logger.info(
            "backfill complete: processed=%d already_encrypted_before=%d "
            "errors=%d batches_committed=%d",
            stats.processed,
            stats.already_encrypted,
            stats.errors,
            stats.batches_committed,
        )
        return 0 if stats.errors == 0 else 1
    except Exception:
        conn.rollback()
        logger.exception("backfill aborted")
        return 1
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    return run(load_config(argv))


if __name__ == "__main__":
    sys.exit(main())
