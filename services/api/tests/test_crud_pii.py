"""Unit tests for the PII-aware customer CRUD write/read path (Finding A).

These run WITHOUT a live database. A FakeSession captures the compiled SQL
text + bind params for each `execute()` and replays a canned result row, so
the tests assert the *shape* of the SQL the dual-mode CRUD layer emits:

* encrypted mode  → ciphertext columns + hmac fingerprint + decrypt-on-read
* plaintext mode  → legacy columns + UNIQUE(email)
* duplicate email → HTTP 409 in both modes

The actual pgcrypto round-trip is covered end-to-end by the T011 backfill
job verification; here we lock the contract that create/read emit the
correct columns and bind the encryption keys.
"""

import importlib

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError


# --------------------------------------------------------------------------- fakes
class FakeResult:
    def __init__(self, row):
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row

    def all(self):
        return [self._row] if self._row is not None else []


class FakeSession:
    """Captures executed SQL + params; replays a queue of canned rows.

    Set ``raise_on_execute`` to an exception instance to simulate a DB error
    (e.g. IntegrityError on a duplicate fingerprint).
    """

    def __init__(self, rows=None, raise_on_execute=None):
        self._rows = list(rows or [])
        self.raise_on_execute = raise_on_execute
        self.executed = []  # list of (sql_text, params)
        self.committed = False
        self.rolled_back = False

    def execute(self, statement, params=None):
        sql = str(statement)
        self.executed.append((sql, params or {}))
        if self.raise_on_execute is not None:
            raise self.raise_on_execute
        row = self._rows.pop(0) if self._rows else None
        return FakeResult(row)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def _reload_crud(monkeypatch, *, pii_enabled, enc_key="enc-key", fp_key="fp-key"):
    """Reload config+crud with PII either enabled or disabled.

    `pii_enabled` is a derived property, so we drive it through the underlying
    key env vars and reconstruct the Settings singleton the modules read.
    """
    if pii_enabled:
        monkeypatch.setenv("PII_ENCRYPTION_KEY", enc_key)
        monkeypatch.setenv("PII_FP_KEY", fp_key)
    else:
        monkeypatch.delenv("PII_ENCRYPTION_KEY", raising=False)
        monkeypatch.delenv("PII_MASTER_KEY", raising=False)
        monkeypatch.delenv("PII_FP_KEY", raising=False)

    import config
    importlib.reload(config)
    import crud
    importlib.reload(crud)
    assert crud.settings.pii_enabled is pii_enabled
    return crud


# --------------------------------------------------------------------------- write
def test_create_customer_encrypted_writes_ciphertext_and_fingerprint(monkeypatch):
    crud = _reload_crud(monkeypatch, pii_enabled=True)
    returned = {
        "id": "11111111-1111-1111-1111-111111111111",
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "phone": "+1 555 0100",
        "company": "Analytical",
    }
    db = FakeSession(rows=[returned])

    result = crud.create_customer(
        db,
        {
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "phone": "+1 555 0100",
            "company": "Analytical",
        },
    )

    sql, params = db.executed[0]
    # Ciphertext + fingerprint columns are written; plaintext PII columns are not.
    assert "pgp_sym_encrypt" in sql
    assert "email_fingerprint" in sql
    assert "hmac(:email, :fp_key, 'sha256')" in sql
    assert "name_enc" in sql and "email_enc" in sql and "phone_enc" in sql
    # Keys are bound, not interpolated.
    assert params["enc_key"] == "enc-key"
    assert params["fp_key"] == "fp-key"
    assert db.committed is True
    assert result["email"] == "ada@example.com"


def test_create_customer_encrypted_null_phone(monkeypatch):
    crud = _reload_crud(monkeypatch, pii_enabled=True)
    db = FakeSession(rows=[{"id": "x", "name": "N", "email": "e@e.com",
                            "phone": None, "company": None}])
    crud.create_customer(db, {"name": "N", "email": "e@e.com"})
    _, params = db.executed[0]
    assert params["phone"] is None  # NULL phone preserved, not encrypted


def test_create_customer_plaintext_legacy_path(monkeypatch):
    crud = _reload_crud(monkeypatch, pii_enabled=False)
    returned = {"id": "abc", "name": "Bob", "email": "bob@e.com",
                "phone": None, "company": None}
    db = FakeSession(rows=[returned])

    crud.create_customer(db, {"name": "Bob", "email": "bob@e.com"})

    sql, _ = db.executed[0]
    assert "pgp_sym_encrypt" not in sql
    assert "email_fingerprint" not in sql
    assert "INSERT INTO customers (name, email, phone, company)" in sql
    assert db.committed is True


# --------------------------------------------------------------------------- dedup 409
@pytest.mark.parametrize("pii_enabled", [True, False])
def test_duplicate_email_raises_409(monkeypatch, pii_enabled):
    crud = _reload_crud(monkeypatch, pii_enabled=pii_enabled)
    integrity = IntegrityError("dup", None, Exception("unique_violation"))
    db = FakeSession(raise_on_execute=integrity)

    with pytest.raises(HTTPException) as excinfo:
        crud.create_customer(db, {"name": "Dup", "email": "dup@e.com"})

    assert excinfo.value.status_code == 409
    assert "dup@e.com" in excinfo.value.detail
    assert db.rolled_back is True


# --------------------------------------------------------------------------- read
def test_get_customer_decrypts_in_encrypted_mode(monkeypatch):
    crud = _reload_crud(monkeypatch, pii_enabled=True)
    db = FakeSession(rows=[{"id": "id1", "name": "Grace", "email": "g@e.com",
                            "phone": None, "company": None}])

    crud.get_customer(db, "id1")

    sql, params = db.executed[0]
    assert "pgp_sym_decrypt(email_enc, :enc_key)" in sql
    assert "COALESCE" in sql  # plaintext fallback for not-yet-backfilled rows
    assert params["enc_key"] == "enc-key"


def test_get_customers_plaintext_mode_no_decrypt(monkeypatch):
    crud = _reload_crud(monkeypatch, pii_enabled=False)
    db = FakeSession(rows=[{"id": "id1", "name": "P", "email": "p@e.com",
                            "phone": None, "company": None}])

    crud.get_customers(db, skip=0, limit=10)

    sql, params = db.executed[0]
    assert "pgp_sym_decrypt" not in sql
    assert "enc_key" not in params
