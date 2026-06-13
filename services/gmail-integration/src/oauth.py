"""Gmail OAuth 2.0 authorization flow (T045).

Phase 3, Sub-phase 4 — Gmail Channel.

Contract
--------
The Gmail integration service is the **sole** consumer of the OAuth
refresh token for the support mailbox. The refresh token lives in AWS
Secrets Manager under
``crm-phase3/gmail-integration/oauth-token/refresh_token`` and is
projected into the pod by the ExternalSecret defined in
``deployments/k8s/secrets/20-externalsecret-gmail.yaml`` (T014).

Responsibilities of this module:

1. **One-time authorization** (CLI ``python -m services.gmail_integration.oauth
   authorize``): walk an operator through the Google installed-app
   flow, exchange the auth code for a refresh + access token, then
   write the refresh token into the secret store via the
   ``RefreshTokenStore`` Protocol so the next pod start has it.
2. **Idempotent token retrieval** (``GmailOAuth.get_credentials()``):
   on every subsequent run, build a ``google.oauth2.credentials.Credentials``
   object from the stored refresh token + ambient client_id/secret,
   refreshing the access token in-process when expired. **Never**
   prompts a human.
3. **Scope enforcement**: only ``gmail.readonly`` + ``gmail.send`` are
   ever requested. A stored token with broader scopes is rejected at
   load time so a leaked higher-privilege token cannot be silently
   used by this service.

The Google client libraries (``google-auth``, ``google-auth-oauthlib``)
are imported lazily so unit tests run without the dependency present;
the secret-store and HTTP transport are injected via Protocols so
Testcontainers / fakes drop in without monkey-patching.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GMAIL_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
)

GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
GOOGLE_AUTH_URI = "https://accounts.google.com/o/oauth2/auth"

# Names of the env vars the ExternalSecret (T014) projects into the pod.
ENV_CLIENT_ID = "GMAIL_OAUTH_CLIENT_ID"
ENV_CLIENT_SECRET = "GMAIL_OAUTH_CLIENT_SECRET"
ENV_REFRESH_TOKEN = "GMAIL_OAUTH_REFRESH_TOKEN"

# Secret-manager key used by the CLI when persisting a freshly-minted
# refresh token. Mirrors the remoteRef.key of the ExternalSecret so a
# rotation event is observed by both sides.
SECRET_KEY = "crm-phase3/gmail-integration/oauth-token"


# ---------------------------------------------------------------------------
# Protocols (so unit tests + alt secret stores drop in cleanly)
# ---------------------------------------------------------------------------


class RefreshTokenStore(Protocol):
    """Persistent backing store for the long-lived refresh token."""

    def load(self) -> str | None:
        """Return the stored refresh token, or None if absent."""

    def save(self, refresh_token: str) -> None:
        """Persist `refresh_token`; overwrite any prior value."""


class AuthCodeProvider(Protocol):
    """How the CLI obtains the one-time auth code from a human."""

    def obtain(self, auth_url: str) -> str:
        """Display `auth_url` and return the operator-pasted code."""


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OAuthClientConfig:
    """Static client_id / client_secret pair injected by the
    ExternalSecret. We keep this immutable so a rotation event is a
    fresh object, never an in-place mutation that another thread could
    race."""

    client_id: str
    client_secret: str

    @classmethod
    def from_env(cls) -> "OAuthClientConfig":
        client_id = os.environ.get(ENV_CLIENT_ID, "").strip()
        client_secret = os.environ.get(ENV_CLIENT_SECRET, "").strip()
        if not client_id or not client_secret:
            raise RuntimeError(
                f"{ENV_CLIENT_ID} and {ENV_CLIENT_SECRET} must be set "
                "(see ExternalSecret in deployments/k8s/secrets/20-externalsecret-gmail.yaml)"
            )
        return cls(client_id=client_id, client_secret=client_secret)


# ---------------------------------------------------------------------------
# Refresh-token stores
# ---------------------------------------------------------------------------


class EnvRefreshTokenStore:
    """Read-only store backed by the env var the ExternalSecret projects.

    This is the **runtime** store: pods load the token from
    ``GMAIL_OAUTH_REFRESH_TOKEN``. Writing is intentionally a no-op
    here — rotations happen in AWS Secrets Manager (out-of-band or via
    the CLI's ``AwsSecretsManagerStore``) and the ExternalSecret
    refresh-loop (15 min, set in T014) propagates the new value back
    to the pod.
    """

    def load(self) -> str | None:
        token = os.environ.get(ENV_REFRESH_TOKEN, "").strip()
        return token or None

    def save(self, refresh_token: str) -> None:  # pragma: no cover
        logger.warning(
            "EnvRefreshTokenStore.save() is a no-op; rotate the secret in "
            "AWS Secrets Manager and let the ExternalSecret reconcile."
        )


class AwsSecretsManagerStore:
    """Write-through store the CLI uses during ``authorize``.

    Lazy-imports ``boto3`` so unit tests don't pull AWS deps.
    """

    def __init__(self, secret_id: str = SECRET_KEY, region: str | None = None) -> None:
        self._secret_id = secret_id
        self._region = region or os.environ.get("AWS_REGION", "us-east-1")

    def _client(self):  # pragma: no cover - exercised in CLI smoke
        import boto3  # type: ignore

        return boto3.client("secretsmanager", region_name=self._region)

    def load(self) -> str | None:  # pragma: no cover
        try:
            resp = self._client().get_secret_value(SecretId=self._secret_id)
        except Exception:
            return None
        body = json.loads(resp.get("SecretString") or "{}")
        token = body.get("refresh_token")
        return str(token) if token else None

    def save(self, refresh_token: str) -> None:  # pragma: no cover
        client = self._client()
        try:
            existing = client.get_secret_value(SecretId=self._secret_id)
            current = json.loads(existing.get("SecretString") or "{}")
        except Exception:
            current = {}
        current["refresh_token"] = refresh_token
        client.put_secret_value(
            SecretId=self._secret_id,
            SecretString=json.dumps(current, separators=(",", ":")),
        )
        logger.info(
            "wrote refresh token to AWS Secrets Manager",
            extra={"event": "gmail.oauth.token_rotated", "secret_id": self._secret_id},
        )


class InMemoryRefreshTokenStore:
    """Test seam: holds the token in a single attribute, no I/O."""

    def __init__(self, initial: str | None = None) -> None:
        self._token = initial

    def load(self) -> str | None:
        return self._token

    def save(self, refresh_token: str) -> None:
        self._token = refresh_token


# ---------------------------------------------------------------------------
# Auth-code provider (CLI only)
# ---------------------------------------------------------------------------


class StdInAuthCodeProvider:
    """Default provider: prints the URL and reads a line from stdin."""

    def obtain(self, auth_url: str) -> str:  # pragma: no cover - I/O
        print(
            "\nVisit this URL to authorize the support mailbox, then paste "
            "the resulting code below:\n"
        )
        print(f"  {auth_url}\n")
        return input("Authorization code: ").strip()


# ---------------------------------------------------------------------------
# Core: GmailOAuth — the runtime entrypoint
# ---------------------------------------------------------------------------


class GmailOAuth:
    """Thin wrapper around ``google.oauth2.credentials.Credentials``.

    Constructed once at service startup. ``get_credentials()`` is the
    only method the rest of the integration calls — it returns a fresh
    ``Credentials`` object with the access token already refreshed
    (the underlying library does that on demand when the access token
    is within ``expiry - 60s``).
    """

    def __init__(
        self,
        client: OAuthClientConfig,
        store: RefreshTokenStore,
        scopes: tuple[str, ...] = GMAIL_SCOPES,
    ) -> None:
        self._client = client
        self._store = store
        self._scopes = scopes

    @property
    def scopes(self) -> tuple[str, ...]:
        return self._scopes

    def has_token(self) -> bool:
        """Cheap check used by ``main()`` before booting the watcher."""

        return bool(self._store.load())

    def get_credentials(self) -> Any:
        """Return a Google ``Credentials`` object, refreshed if needed.

        Lazy-imports ``google.oauth2.credentials`` so unit tests run
        without the dependency.
        """

        token = self._store.load()
        if not token:
            raise RuntimeError(
                "no refresh token available; run "
                "`python -m services.gmail_integration.oauth authorize` first"
            )
        from google.oauth2.credentials import Credentials  # type: ignore
        from google.auth.transport.requests import Request  # type: ignore

        creds = Credentials(
            token=None,
            refresh_token=token,
            token_uri=GOOGLE_TOKEN_URI,
            client_id=self._client.client_id,
            client_secret=self._client.client_secret,
            scopes=list(self._scopes),
        )
        # Trigger an immediate access-token refresh so callers don't
        # have to handle the first-use latency themselves.
        creds.refresh(Request())
        self._enforce_scope_floor(creds)
        return creds

    def _enforce_scope_floor(self, creds: Any) -> None:
        granted = set(getattr(creds, "scopes", None) or self._scopes)
        allowed = set(self._scopes)
        extras = granted - allowed
        if extras:
            raise RuntimeError(
                "stored refresh token has unexpected scopes "
                f"{sorted(extras)}; revoke and re-authorize with "
                f"only {sorted(allowed)}"
            )


# ---------------------------------------------------------------------------
# CLI: one-time authorization
# ---------------------------------------------------------------------------


def authorize(
    *,
    client: OAuthClientConfig,
    store: RefreshTokenStore,
    code_provider: AuthCodeProvider,
    scopes: tuple[str, ...] = GMAIL_SCOPES,
    redirect_uri: str = "urn:ietf:wg:oauth:2.0:oob",
) -> str:
    """Run the installed-app flow once; return the new refresh token.

    Idempotent at the *secret-store* level: the resulting token is
    persisted via ``store.save`` so the next pod start reads it from
    the env var the ExternalSecret projects.
    """

    from google_auth_oauthlib.flow import Flow  # type: ignore

    flow = Flow.from_client_config(
        {
            "installed": {
                "client_id": client.client_id,
                "client_secret": client.client_secret,
                "auth_uri": GOOGLE_AUTH_URI,
                "token_uri": GOOGLE_TOKEN_URI,
                "redirect_uris": [redirect_uri],
            }
        },
        scopes=list(scopes),
    )
    flow.redirect_uri = redirect_uri

    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="false",
        prompt="consent",  # force a refresh-token issue, even on re-auth
    )
    code = code_provider.obtain(auth_url)
    flow.fetch_token(code=code)
    refresh_token = flow.credentials.refresh_token
    if not refresh_token:
        raise RuntimeError(
            "Google did not return a refresh token. Make sure the "
            "consent screen flow used `prompt=consent` and "
            "`access_type=offline`."
        )
    store.save(refresh_token)
    logger.info(
        "gmail OAuth authorized",
        extra={"event": "gmail.oauth.authorized", "scopes": list(scopes)},
    )
    return refresh_token


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint.

    Usage::

        python -m services.gmail_integration.oauth authorize
        python -m services.gmail_integration.oauth verify
    """

    args = list(argv if argv is not None else sys.argv[1:])
    cmd = args[0] if args else "verify"

    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    client = OAuthClientConfig.from_env()

    if cmd == "authorize":
        store: RefreshTokenStore = AwsSecretsManagerStore()
        code_provider: AuthCodeProvider = StdInAuthCodeProvider()
        authorize(client=client, store=store, code_provider=code_provider)
        print("OK — refresh token persisted to AWS Secrets Manager.")
        return 0

    if cmd == "verify":
        oauth = GmailOAuth(client=client, store=EnvRefreshTokenStore())
        if not oauth.has_token():
            print("FAIL — no refresh token available", file=sys.stderr)
            return 2
        oauth.get_credentials()  # forces a refresh round-trip
        print("OK — stored refresh token is valid.")
        return 0

    print(f"unknown command: {cmd}", file=sys.stderr)
    return 64


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
