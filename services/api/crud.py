"""CRUD functions for customers and tickets.

PII handling (Constitution §V / FR-019)
---------------------------------------
The ``customers`` table stores email / phone / name as pgcrypto-encrypted
BYTEA (``email_enc`` / ``phone_enc`` / ``name_enc``) once migration 007 +
the T011 backfill job have run, with a deterministic
``email_fingerprint = hmac(email, PII_FP_KEY, 'sha256')`` carrying the
UNIQUE/dedup contract that the plaintext ``UNIQUE(email)`` constraint used
to hold.

This module supports BOTH shapes via :func:`config.Settings.pii_enabled`:

* **Encrypted mode** (both ``PII_ENCRYPTION_KEY`` and ``PII_FP_KEY`` set):
  writes ciphertext + fingerprint, never plaintext; dedups on the
  fingerprint's partial UNIQUE index; decrypts on read (with a plaintext
  fallback so rows the backfill has not yet touched still resolve).
* **Legacy plaintext mode** (either key absent — local dev that has not
  applied migration 007): the original Phase 2 plaintext columns +
  ``UNIQUE(email)`` 409 contract.

The SQL idioms here mirror the authoritative T011 job at
``services/api/jobs/pii_backfill.py`` so encrypt-on-write and
encrypt-on-backfill produce byte-compatible ciphertext.
"""

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config import settings


# ---------------------------------------------------------------------------
# Customers — read path
# ---------------------------------------------------------------------------


def _customer_select_columns() -> str:
    """Return the SELECT column list for a customer row.

    In encrypted mode the PII columns are decrypted on the way out, with a
    COALESCE fallback onto any still-plaintext value so rows the backfill has
    not yet processed (or a freshly-migrated table mid-backfill) still
    resolve to the expected response shape.
    """
    if settings.pii_enabled:
        return (
            "id, "
            "COALESCE(pgp_sym_decrypt(name_enc, :enc_key), name) AS name, "
            "COALESCE(pgp_sym_decrypt(email_enc, :enc_key), email) AS email, "
            "CASE WHEN phone_enc IS NOT NULL "
            "     THEN pgp_sym_decrypt(phone_enc, :enc_key) "
            "     ELSE phone END AS phone, "
            "company"
        )
    return "id, name, email, phone, company"


def _pii_params() -> dict:
    """Bind params required by the decrypt expressions (empty in legacy mode)."""
    if settings.pii_enabled:
        return {"enc_key": settings.pii_encryption_key}
    return {}


def get_customer(db: Session, customer_id: str):
    """Query a single customer by ID, decrypting PII when encryption is on."""
    result = db.execute(
        text(
            f"SELECT {_customer_select_columns()} FROM customers WHERE id = :id"
        ),
        {"id": customer_id, **_pii_params()},
    )
    row = result.mappings().first()
    if row is None:
        return None
    return dict(row)


def get_customers(db: Session, skip: int = 0, limit: int = 10):
    """Query customers with basic pagination, decrypting PII when on."""
    result = db.execute(
        text(
            f"SELECT {_customer_select_columns()} FROM customers "
            "ORDER BY created_at DESC OFFSET :skip LIMIT :limit"
        ),
        {"skip": skip, "limit": limit, **_pii_params()},
    )
    return [dict(row) for row in result.mappings().all()]


# ---------------------------------------------------------------------------
# Customers — write path
# ---------------------------------------------------------------------------


def _create_customer_encrypted(db: Session, customer_data: dict) -> dict:
    """Insert a customer with pgcrypto-encrypted PII + email fingerprint.

    Plaintext email/phone/name are NEVER written; the email_fingerprint
    (deterministic HMAC) carries the dedup/UNIQUE contract. RETURNING
    decrypts the ciphertext back so the API response still exposes the
    plaintext the caller submitted.
    """
    result = db.execute(
        text(
            "INSERT INTO customers "
            "    (name_enc, email_enc, phone_enc, email_fingerprint, company) "
            "VALUES ("
            "    pgp_sym_encrypt(:name, :enc_key), "
            "    pgp_sym_encrypt(:email, :enc_key), "
            "    CASE WHEN :phone IS NULL THEN NULL "
            "         ELSE pgp_sym_encrypt(:phone, :enc_key) END, "
            "    hmac(:email, :fp_key, 'sha256'), "
            "    :company "
            ") "
            "RETURNING id, "
            "    pgp_sym_decrypt(name_enc, :enc_key) AS name, "
            "    pgp_sym_decrypt(email_enc, :enc_key) AS email, "
            "    CASE WHEN phone_enc IS NOT NULL "
            "         THEN pgp_sym_decrypt(phone_enc, :enc_key) "
            "         ELSE NULL END AS phone, "
            "    company"
        ),
        {
            "name": customer_data["name"],
            "email": customer_data["email"],
            "phone": customer_data.get("phone"),
            "company": customer_data.get("company"),
            "enc_key": settings.pii_encryption_key,
            "fp_key": settings.pii_fp_key,
        },
    )
    row = result.mappings().first()
    db.commit()
    return dict(row)


def _create_customer_plaintext(db: Session, customer_data: dict) -> dict:
    """Legacy Phase 2 insert: plaintext columns + UNIQUE(email) dedup.

    Used only when PII encryption keys are not configured (local dev that has
    not applied migration 007).
    """
    result = db.execute(
        text(
            "INSERT INTO customers (name, email, phone, company) "
            "VALUES (:name, :email, :phone, :company) "
            "RETURNING id, name, email, phone, company"
        ),
        {
            "name": customer_data["name"],
            "email": customer_data["email"],
            "phone": customer_data.get("phone"),
            "company": customer_data.get("company"),
        },
    )
    row = result.mappings().first()
    db.commit()
    return dict(row)


def create_customer(db: Session, customer_data: dict):
    """Insert a new customer row and return the saved row.

    The ``id`` column is auto-generated by the database (UUID default).
    Encryption mode is selected by ``settings.pii_enabled``. In both modes a
    duplicate email surfaces as HTTP 409 — via the ``email_fingerprint``
    partial UNIQUE index when encrypted, or the plaintext ``UNIQUE(email)``
    constraint when not.
    """
    try:
        if settings.pii_enabled:
            return _create_customer_encrypted(db, customer_data)
        return _create_customer_plaintext(db, customer_data)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Customer with email '{customer_data.get('email')}' already exists",
        ) from exc


# ---------------------------------------------------------------------------
# Tickets
# ---------------------------------------------------------------------------


def get_tickets(db: Session, skip: int = 0, limit: int = 10):
    """Query tickets with basic pagination."""
    result = db.execute(
        text(
            "SELECT id, ticket_number, customer_id, channel, status FROM tickets "
            "ORDER BY created_at DESC OFFSET :skip LIMIT :limit"
        ),
        {"skip": skip, "limit": limit},
    )
    return [dict(row) for row in result.mappings().all()]


def create_ticket(db: Session, ticket_data: dict):
    """Insert a new ticket row and return a dict matching TicketResponse."""
    result = db.execute(
        text(
            "INSERT INTO tickets (ticket_number, customer_id, channel) "
            "VALUES (:ticket_number, :customer_id, :channel) "
            "RETURNING id, ticket_number, customer_id, channel, status"
        ),
        {
            "ticket_number": ticket_data["ticket_number"],
            "customer_id": str(ticket_data["customer_id"]),
            "channel": ticket_data["channel"],
        },
    )
    db.commit()
    return dict(result.mappings().first())
