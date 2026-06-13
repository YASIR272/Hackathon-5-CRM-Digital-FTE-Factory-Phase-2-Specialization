"""PII redaction for structured log payloads.

Task: T012 (Sub-Phase 1 — Foundation Hardening).

Contract
--------
* Redact values whose key name matches any of the configured sensitive fields
  (default: ``email``, ``phone``, ``name``, ``ssn``, ``credit_card``).
* Key matching is **case-insensitive** and **substring-based** (partial match):
  ``user_email``, ``customerPhone``, ``Full-Name``, ``SSN_last4`` all redact.
* Works recursively across ``dict``, ``list``, ``tuple``, and ``set`` structures.
* **Pure function** — never mutates the input; a fresh container is returned.
* Replacement value is ``"***REDACTED***"`` (constant ``REDACTED``).
* Unknown / exotic structures are returned as-is (safe fallback). The redactor
  never raises on malformed payloads.

This module is dependency-free (stdlib only) so it can be imported from every
service without pulling heavyweight logging frameworks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence, Set
from typing import Any, Iterable

__all__ = ["REDACTED", "SENSITIVE_FIELDS", "PIIRedactor", "redact"]

REDACTED: str = "***REDACTED***"

# Default sensitive fields per Phase 3 constitution (PII taxonomy).
SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {"email", "phone", "name", "ssn", "credit_card"}
)


class PIIRedactor:
    """Redact PII values from arbitrarily nested log payloads.

    The redactor is configured once with a set of sensitive field tokens and
    then reused; instances are stateless and safe to share across threads.

    Parameters
    ----------
    sensitive_fields:
        Iterable of field-name tokens to redact. Matching is case-insensitive
        and substring-based, so ``"name"`` matches ``"full_name"`` and
        ``"customerName"``. Defaults to :data:`SENSITIVE_FIELDS`.
    replacement:
        Value substituted in place of any matched field. Defaults to
        :data:`REDACTED`.
    """

    __slots__ = ("_tokens", "_replacement")

    def __init__(
        self,
        sensitive_fields: Iterable[str] | None = None,
        replacement: str = REDACTED,
    ) -> None:
        tokens = sensitive_fields if sensitive_fields is not None else SENSITIVE_FIELDS
        # Normalise each token to a lowercase alnum-only form so the stored
        # token set matches regardless of underscores, dashes, or camelCase in
        # caller keys (see _is_sensitive).
        normalised = {
            self._normalise_key(t) for t in tokens if t and t.strip()
        }
        normalised.discard("")
        self._tokens: tuple[str, ...] = tuple(sorted(normalised))
        self._replacement = replacement

    _NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

    @classmethod
    def _normalise_key(cls, key: str) -> str:
        return cls._NON_ALNUM_RE.sub("", key.lower())

    # ------------------------------------------------------------------ API
    def redact(self, payload: Any) -> Any:
        """Return a deep-copied, redacted version of ``payload``.

        The input is never mutated. Containers are reconstructed; scalars are
        returned by reference (immutable in Python).
        """
        return self._walk(payload)

    __call__ = redact  # convenience: PIIRedactor()(payload)

    # ---------------------------------------------------------------- internals
    def _is_sensitive(self, key: Any) -> bool:
        if not isinstance(key, str):
            return False
        # Strip non-alphanumeric characters so "credit_card" matches
        # "creditCardNumber" and "credit-card-last4" alike.
        normalised = self._normalise_key(key)
        if not normalised:
            return False
        return any(token in normalised for token in self._tokens)

    def _walk(self, value: Any) -> Any:
        # Mapping (dict, OrderedDict, ...): rebuild a plain dict preserving order.
        if isinstance(value, Mapping):
            result: dict[Any, Any] = {}
            for k, v in value.items():
                if self._is_sensitive(k):
                    # Redact the whole subtree rooted at a sensitive key — a
                    # dict of PII is still PII.
                    result[k] = self._replacement
                else:
                    result[k] = self._walk(v)
            return result

        # Strings and bytes must be handled before the generic Sequence branch
        # (they are sequences of characters in Python).
        if isinstance(value, (str, bytes, bytearray)):
            return value

        if isinstance(value, Sequence):
            walked = [self._walk(item) for item in value]
            # Preserve tuple identity; everything else becomes a list.
            if isinstance(value, tuple):
                return tuple(walked)
            return walked

        if isinstance(value, Set):
            # Sets cannot hold mutable redacted dicts, so we degrade to a list
            # when any element needed rewriting. Plain sets of scalars pass
            # through unchanged.
            walked_set = [self._walk(item) for item in value]
            if all(isinstance(item, type(orig)) and item == orig
                   for item, orig in zip(walked_set, value)):
                return set(walked_set) if isinstance(value, set) else frozenset(walked_set)
            return walked_set

        # Scalars / unknown custom objects: pass through unchanged (safe fallback).
        return value


# Module-level convenience helper using the default configuration.
_DEFAULT = PIIRedactor()


def redact(payload: Any) -> Any:
    """Redact ``payload`` using the default sensitive-field set.

    Equivalent to ``PIIRedactor().redact(payload)`` but avoids allocating a
    new redactor per call.
    """
    return _DEFAULT.redact(payload)
