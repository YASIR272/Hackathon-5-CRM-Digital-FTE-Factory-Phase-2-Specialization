#!/usr/bin/env python3
"""
Phase 1 to Phase 2 Data Migration Script.

Migrates JSON data from Phase 1 flat files into Phase 2 PostgreSQL tables:
  - customers
  - tickets
  - interactions
  - customer_memory

Usage:
    python migrate_phase1_data.py --phase1-dir /path/to/phase1/data
    python migrate_phase1_data.py --phase1-dir /path/to/phase1/data --dry-run
"""

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from psycopg2.extras import Json


# ---------------------------------------------------------------------------
# Database connection
# ---------------------------------------------------------------------------

def get_connection():
    """Connect to PostgreSQL using environment variables."""
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        dbname=os.environ.get("POSTGRES_DB", "crm_digital_fte"),
        user=os.environ.get("POSTGRES_USER", "postgres"),
        password=os.environ.get("POSTGRES_PASSWORD", "postgres"),
    )


# ---------------------------------------------------------------------------
# File loading helpers
# ---------------------------------------------------------------------------

def load_json(path: Path) -> list | dict:
    """Load a JSON file; return empty list if missing."""
    if not path.exists():
        print(f"  [skip] {path} not found")
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Migrate each table
# ---------------------------------------------------------------------------

def migrate_customers(cur, data: list) -> int:
    """Insert customers, skip duplicates by email (idempotent)."""
    inserted = 0
    for row in data:
        cur.execute(
            """
            INSERT INTO customers (id, name, email, phone, company, status, vip_status, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING
            """,
            (
                row.get("id", str(uuid.uuid4())),
                row["name"],
                row["email"],
                row.get("phone"),
                row.get("company"),
                row.get("status", "active"),
                row.get("vip_status", False),
                row.get("created_at", datetime.now(timezone.utc).isoformat()),
                row.get("updated_at", datetime.now(timezone.utc).isoformat()),
            ),
        )
        inserted += cur.rowcount
    return inserted


def migrate_tickets(cur, data: list) -> int:
    """Insert tickets, skip duplicates by ticket_number (idempotent)."""
    inserted = 0
    for row in data:
        cur.execute(
            """
            INSERT INTO tickets (id, ticket_number, customer_id, channel, status, assigned_team, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (ticket_number) DO NOTHING
            """,
            (
                row.get("id", str(uuid.uuid4())),
                row["ticket_number"],
                row["customer_id"],
                row.get("channel", "email"),
                row.get("status", "open"),
                row.get("assigned_team"),
                row.get("created_at", datetime.now(timezone.utc).isoformat()),
                row.get("updated_at", datetime.now(timezone.utc).isoformat()),
            ),
        )
        inserted += cur.rowcount
    return inserted


def migrate_interactions(cur, data: list) -> int:
    """Insert interactions, skip duplicates by id (idempotent)."""
    inserted = 0
    for row in data:
        row_id = row.get("id", str(uuid.uuid4()))
        cur.execute(
            """
            INSERT INTO interactions (id, ticket_id, customer_id, channel, direction, message_text, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                row_id,
                row["ticket_id"],
                row["customer_id"],
                row.get("channel", "email"),
                row.get("direction", "inbound"),
                row.get("message_text", ""),
                row.get("created_at", datetime.now(timezone.utc).isoformat()),
                row.get("updated_at", datetime.now(timezone.utc).isoformat()),
            ),
        )
        inserted += cur.rowcount
    return inserted


def migrate_memory(cur, data: list) -> int:
    """Insert customer_memory, skip duplicates by customer_id (idempotent)."""
    inserted = 0
    for row in data:
        cur.execute(
            """
            INSERT INTO customer_memory (customer_id, interaction_count, channels_used, main_topics, sentiment_trend, engagement_level, communication_style, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (customer_id) DO NOTHING
            """,
            (
                row["customer_id"],
                row.get("interaction_count", 0),
                Json(row.get("channels_used", [])),
                Json(row.get("main_topics", [])),
                Json(row.get("sentiment_trend", [])),
                row.get("engagement_level", "neutral"),
                row.get("communication_style", "neutral"),
                row.get("updated_at", datetime.now(timezone.utc).isoformat()),
            ),
        )
        inserted += cur.rowcount
    return inserted


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Migrate Phase 1 JSON data to Phase 2 PostgreSQL.")
    parser.add_argument("--phase1-dir", required=True, help="Path to Phase 1 data directory containing JSON files.")
    parser.add_argument("--dry-run", action="store_true", help="Load and validate data without writing to the database.")
    args = parser.parse_args()

    phase1_dir = Path(args.phase1_dir)
    if not phase1_dir.is_dir():
        print(f"Error: {phase1_dir} is not a valid directory.")
        sys.exit(1)

    print(f"Phase 1 data directory: {phase1_dir}")
    print(f"Dry run: {args.dry_run}")
    print("-" * 50)

    # Load JSON files
    customers = load_json(phase1_dir / "customers.json")
    tickets = load_json(phase1_dir / "tickets.json")
    interactions = load_json(phase1_dir / "interactions.json")
    memory = load_json(phase1_dir / "customer_memory.json")

    print(f"\nRecords found:")
    print(f"  customers:       {len(customers)}")
    print(f"  tickets:         {len(tickets)}")
    print(f"  interactions:    {len(interactions)}")
    print(f"  customer_memory: {len(memory)}")

    if args.dry_run:
        print("\n[DRY RUN] No data written to database.")
        print("Done.")
        return

    # Connect and migrate
    conn = get_connection()
    try:
        cur = conn.cursor()

        c = migrate_customers(cur, customers)
        t = migrate_tickets(cur, tickets)
        i = migrate_interactions(cur, interactions)
        m = migrate_memory(cur, memory)

        conn.commit()
        cur.close()

        print(f"\nMigration summary:")
        print(f"  customers inserted:       {c}")
        print(f"  tickets inserted:         {t}")
        print(f"  interactions inserted:    {i}")
        print(f"  customer_memory inserted: {m}")
        print("\nMigration completed successfully.")

    except Exception as e:
        conn.rollback()
        print(f"\nError during migration: {e}")
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
