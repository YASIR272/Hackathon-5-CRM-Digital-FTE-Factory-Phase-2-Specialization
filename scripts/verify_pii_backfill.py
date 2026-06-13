"""
End-to-end verification for T011.

Spins up a fresh schema on the disposable PG15 container, seeds
plaintext customers, runs the backfill job, and asserts the
T011 acceptance criteria:

* ``count of plaintext rows is zero``
* ``random sampled rows decrypt back to the expected plaintext``
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parents[1]
MIG_DIR = ROOT / "database" / "migrations"
SCHEMA_SQL = ROOT / "database" / "schema.sql"

DSN = "host=127.0.0.1 port=55432 user=postgres password=test dbname=migtest"
MASTER_KEY = "verify-master-key-CHANGE_ME"
FP_KEY = "verify-fp-key-CHANGE_ME"

SEED = [
    ("Alice Anders",   "alice@example.com",    "+15551110001", "Acme"),
    ("Bob Baker",      "bob@example.com",      None,            "Beta"),
    ("Carol Chen",     "carol@example.com",    "+15551110003", None),
    ("Dan Diaz",       "dan@example.com",      "+15551110004", "Delta"),
    ("Eve Epsilon",    "eve@example.com",      "+15551110005", "Epsilon Co"),
]


def ensure_jobs_importable() -> None:
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "services" / "api"))


def reset_schema(conn) -> None:
    with conn.cursor() as cur:
        # Drop whatever may remain from prior runs.
        cur.execute("DROP TABLE IF EXISTS customer_memory CASCADE")
        cur.execute("DROP TABLE IF EXISTS interactions CASCADE")
        cur.execute("DROP TABLE IF EXISTS tickets CASCADE")
        cur.execute("DROP TABLE IF EXISTS customers CASCADE")
        cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        cur.execute((MIG_DIR / "007_customers_pii_encryption.up.sql").read_text(encoding="utf-8"))
        conn.commit()


def seed(conn) -> None:
    with conn.cursor() as cur:
        for name, email, phone, company in SEED:
            cur.execute(
                "INSERT INTO customers (name, email, phone, company) VALUES (%s, %s, %s, %s)",
                (name, email, phone, company),
            )
        conn.commit()


def count_plaintext(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM customers "
            "WHERE email IS NOT NULL OR phone IS NOT NULL OR name IS NOT NULL"
        )
        return cur.fetchone()[0]


def verify_decryption(conn) -> bool:
    expected = {email: (name, phone) for name, email, phone, _ in SEED}
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT pgp_sym_decrypt(email_enc, %s) AS email,
                   pgp_sym_decrypt(name_enc, %s)  AS name,
                   CASE WHEN phone_enc IS NULL THEN NULL
                        ELSE pgp_sym_decrypt(phone_enc, %s) END AS phone
            FROM customers
            """,
            (MASTER_KEY, MASTER_KEY, MASTER_KEY),
        )
        rows = cur.fetchall()
    if len(rows) != len(SEED):
        print(f"FAIL: row count {len(rows)} != expected {len(SEED)}")
        return False
    for r in rows:
        exp = expected.get(r["email"])
        if exp is None:
            print(f"FAIL: unexpected decrypted email {r['email']!r}")
            return False
        exp_name, exp_phone = exp
        if r["name"] != exp_name:
            print(f"FAIL: name mismatch for {r['email']}: got {r['name']!r}, want {exp_name!r}")
            return False
        if (r["phone"] or None) != (exp_phone or None):
            print(f"FAIL: phone mismatch for {r['email']}: got {r['phone']!r}, want {exp_phone!r}")
            return False
    return True


def main() -> int:
    ensure_jobs_importable()
    from services.api.jobs.pii_backfill import BackfillConfig, run  # noqa: WPS433

    conn = psycopg2.connect(DSN)
    try:
        reset_schema(conn)
        seed(conn)

        pre = count_plaintext(conn)
        print(f"seeded plaintext rows: {pre}")
        assert pre == len(SEED), f"seed failed: {pre}"

        os.environ["PII_ENCRYPTION_KEY"] = MASTER_KEY
        os.environ["PII_FP_KEY"] = FP_KEY
        cfg = BackfillConfig(
            dsn=DSN,
            encryption_key=MASTER_KEY,
            fingerprint_key=FP_KEY,
            batch_size=100,
            sample_size=5,
            dry_run=False,
            drop_plaintext_columns=False,
            fail_fast=False,
        )
        rc = run(cfg)
        if rc != 0:
            print(f"FAIL: backfill exit code {rc}")
            return rc

        conn.commit()  # refresh visibility
        post = count_plaintext(conn)
        print(f"plaintext rows after run: {post}")
        if post != 0:
            print("FAIL: T011 acceptance A (plaintext count == 0)")
            return 1

        if not verify_decryption(conn):
            print("FAIL: T011 acceptance B (sampled decrypt)")
            return 1

        # idempotency: re-running must be a no-op (still 0 plaintext, still decryptable)
        rc = run(cfg)
        if rc != 0:
            print(f"FAIL: idempotent re-run exit code {rc}")
            return rc
        if count_plaintext(conn) != 0 or not verify_decryption(conn):
            print("FAIL: idempotent re-run altered state")
            return 1

        print("\nT011 ACCEPTANCE: PASS")
        print(" - plaintext row count == 0                     [OK]")
        print(" - every seeded row decrypts back to expected   [OK]")
        print(" - re-run is idempotent                         [OK]")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
