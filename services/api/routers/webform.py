"""Public web form ingestion endpoint (T034).

POST /api/webform — entry point for the Next.js public support page
(T031–T033). Order of operations on every request:

1. CSRF double-submit: header `x-csrf-token` MUST equal the `crm_csrf`
   cookie minted by the Next.js middleware. Mismatch → 403.
2. Per-IP rate limit: 20 requests / hour, keyed on `x-forwarded-for`
   (the Next.js proxy preserves the real client IP — see T032).
3. Pydantic v2 body validation (`WebFormRequest`). Wire shape mirrors
   `web/src/lib/webform-schema.ts` (snake_case).
4. Per-customer rate limit: 100 / hour, keyed on the resolved
   contact_value (lower-cased email or normalised phone).
5. reCAPTCHA v3 verification: score MUST be > 0.5 in production.
   Skipped only when `RECAPTCHA_SECRET_KEY` is unset (local dev).
6. Publish to Kafka topic `inbound.webform` with the correlation_id
   propagated as a Kafka header so T036's ingest consumer can stitch
   the trace together.

Returns 202 Accepted with `{ "message_id": "<uuid4>" }`. The
message_id doubles as the dedup key consumed by T036 against the
`processed_messages` table.

This module is intentionally framework-thin: Redis client, Kafka
producer, and reCAPTCHA verifier are injected via FastAPI
dependencies so the Testcontainers integration test can swap them
for in-process fakes without monkey-patching.
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from typing import Annotated, Literal, Optional, Protocol

import httpx
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)

router = APIRouter(tags=["webform"])

CSRF_COOKIE = "crm_csrf"
CSRF_HEADER = "x-csrf-token"
CORRELATION_HEADER = "x-correlation-id"

INBOUND_WEBFORM_TOPIC = "inbound.webform"

RATE_LIMIT_PER_IP = 20
RATE_LIMIT_PER_CUSTOMER = 100
RATE_LIMIT_WINDOW_SECONDS = 3600  # one hour

RECAPTCHA_VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"
RECAPTCHA_SCORE_THRESHOLD = 0.5
RECAPTCHA_TIMEOUT_SECONDS = 5.0

PHONE_REGEX = re.compile(r"^\+?[0-9 ()\-]{7,20}$")


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class WebFormRequest(BaseModel):
    """Inbound web-form payload.

    Mirrors the wire shape produced by `web/src/lib/webform-schema.ts`
    `toPayload()` — keep these in lock-step. The OpenAPI contract at
    `specs/001-phase3-integration/contracts/webform.openapi.yaml`
    (T035) is generated from this model.
    """

    name: str = Field(min_length=2, max_length=120)
    contact_method: Literal["email", "phone"]
    contact_value: str = Field(min_length=1, max_length=320)
    category: Optional[Literal["billing", "technical", "account", "general"]] = None
    message: str = Field(min_length=10, max_length=4000)
    recaptcha_token: Optional[str] = Field(default=None, max_length=4096)

    @field_validator("name", "contact_value", "message")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @model_validator(mode="after")
    def _validate_contact_value(self) -> "WebFormRequest":
        if self.contact_method == "email":
            try:
                from email_validator import EmailNotValidError, validate_email

                normalised = validate_email(
                    self.contact_value.lower(), check_deliverability=False
                ).normalized
            except (ImportError, Exception) as exc:  # pragma: no cover
                # email-validator is a hard dep via pydantic[email]; fall
                # back to a permissive shape check only if it's missing.
                if "EmailNotValidError" in repr(type(exc)):
                    raise ValueError(
                        f"contact_value is not a valid email: {exc}"
                    ) from exc
                if "@" not in self.contact_value:
                    raise ValueError("contact_value is not a valid email") from exc
                normalised = self.contact_value.lower()
            object.__setattr__(self, "contact_value", normalised)
        else:
            if not PHONE_REGEX.match(self.contact_value):
                raise ValueError("contact_value is not a valid phone number")
        return self


class WebFormAccepted(BaseModel):
    """Response body for a successful submission."""

    message_id: uuid.UUID
    correlation_id: uuid.UUID
    status: Literal["accepted"] = "accepted"


# ---------------------------------------------------------------------------
# Dependency protocols (so the integration test can substitute fakes)
# ---------------------------------------------------------------------------


class RateLimiter(Protocol):
    """Tiny async interface — implemented by the Redis adapter below."""

    async def hit(self, key: str, limit: int, window_seconds: int) -> int:
        """Increment counter for `key`; return the post-increment value."""


class KafkaPublisher(Protocol):
    async def publish(
        self,
        topic: str,
        value: bytes,
        key: bytes | None = None,
        headers: list[tuple[str, bytes]] | None = None,
    ) -> None:
        ...


class RecaptchaVerifier(Protocol):
    async def verify(self, token: str, remote_ip: str | None) -> float:
        """Return the reCAPTCHA v3 score. Raise ValueError on failure."""


# ---------------------------------------------------------------------------
# Redis-backed rate limiter (lazy import so unit tests don't need redis)
# ---------------------------------------------------------------------------


class RedisRateLimiter:
    """Sliding-fixed-window counter: INCR + EXPIRE in a single round-trip.

    Good enough for hour-scale gates; T079+ will revisit with a true
    sliding window if soak-test data shows boundary bursts that matter.
    """

    def __init__(self, client: object) -> None:
        self._client = client

    async def hit(self, key: str, limit: int, window_seconds: int) -> int:
        client = self._client
        # `redis.asyncio` returns awaitables; the sync `redis` client returns
        # plain ints. We support both so unit tests can use a fakeredis sync.
        pipe = client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds)
        result = pipe.execute()
        if hasattr(result, "__await__"):
            result = await result  # type: ignore[assignment]
        count = int(result[0])
        return count


def _build_redis_client():
    """Lazy redis client builder. Returns None when redis is unavailable."""

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    try:
        import redis.asyncio as redis_async  # type: ignore
    except ImportError:  # pragma: no cover - optional dep
        logger.warning("redis package not installed; rate limiting disabled")
        return None
    return redis_async.from_url(url, encoding="utf-8", decode_responses=True)


_RATE_LIMITER_SINGLETON: RateLimiter | None = None


async def get_rate_limiter() -> RateLimiter:
    global _RATE_LIMITER_SINGLETON
    if _RATE_LIMITER_SINGLETON is not None:
        return _RATE_LIMITER_SINGLETON
    client = _build_redis_client()
    if client is None:
        _RATE_LIMITER_SINGLETON = _NullRateLimiter()
    else:
        _RATE_LIMITER_SINGLETON = RedisRateLimiter(client)
    return _RATE_LIMITER_SINGLETON


class _NullRateLimiter:
    """Dev fallback when redis is unreachable — never blocks."""

    async def hit(self, key: str, limit: int, window_seconds: int) -> int:
        return 1


# ---------------------------------------------------------------------------
# aiokafka publisher (lazy import; one shared producer per process)
# ---------------------------------------------------------------------------


class _AioKafkaPublisher:
    def __init__(self, bootstrap_servers: str) -> None:
        self._bootstrap = bootstrap_servers
        self._producer = None

    async def _ensure(self):
        if self._producer is not None:
            return self._producer
        from aiokafka import AIOKafkaProducer  # type: ignore

        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap,
            enable_idempotence=True,
            acks="all",
            linger_ms=20,
        )
        await self._producer.start()
        return self._producer

    async def publish(
        self,
        topic: str,
        value: bytes,
        key: bytes | None = None,
        headers: list[tuple[str, bytes]] | None = None,
    ) -> None:
        producer = await self._ensure()
        await producer.send_and_wait(topic, value=value, key=key, headers=headers)


_KAFKA_SINGLETON: KafkaPublisher | None = None


async def get_kafka_publisher() -> KafkaPublisher:
    global _KAFKA_SINGLETON
    if _KAFKA_SINGLETON is not None:
        return _KAFKA_SINGLETON
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    try:
        import aiokafka  # noqa: F401
    except ImportError:  # pragma: no cover - optional dep
        logger.warning("aiokafka not installed; webform publish will no-op")
        _KAFKA_SINGLETON = _NullPublisher()
        return _KAFKA_SINGLETON
    _KAFKA_SINGLETON = _AioKafkaPublisher(bootstrap)
    return _KAFKA_SINGLETON


class _NullPublisher:
    async def publish(self, *args, **kwargs) -> None:  # pragma: no cover
        logger.warning("kafka publisher unavailable; dropping message: %s", args)


# ---------------------------------------------------------------------------
# reCAPTCHA v3 verifier
# ---------------------------------------------------------------------------


class GoogleRecaptchaVerifier:
    def __init__(self, secret: str) -> None:
        self._secret = secret

    async def verify(self, token: str, remote_ip: str | None) -> float:
        async with httpx.AsyncClient(timeout=RECAPTCHA_TIMEOUT_SECONDS) as http:
            data = {"secret": self._secret, "response": token}
            if remote_ip:
                data["remoteip"] = remote_ip
            resp = await http.post(RECAPTCHA_VERIFY_URL, data=data)
        resp.raise_for_status()
        body = resp.json()
        if not body.get("success"):
            raise ValueError(
                f"recaptcha rejected: {body.get('error-codes', 'unknown')}"
            )
        return float(body.get("score", 0.0))


async def get_recaptcha_verifier() -> RecaptchaVerifier | None:
    secret = os.getenv("RECAPTCHA_SECRET_KEY")
    if not secret:
        return None
    return GoogleRecaptchaVerifier(secret)


# ---------------------------------------------------------------------------
# CSRF + rate-limit dependencies
# ---------------------------------------------------------------------------


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def csrf_double_submit(
    request: Request,
    x_csrf_token: Annotated[Optional[str], Header(alias=CSRF_HEADER)] = None,
    crm_csrf: Annotated[Optional[str], Cookie(alias=CSRF_COOKIE)] = None,
) -> None:
    """Reject the request if header and cookie tokens disagree."""

    if not x_csrf_token or not crm_csrf or x_csrf_token != crm_csrf:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="csrf_token_invalid",
        )


async def enforce_ip_rate_limit(
    request: Request,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> None:
    ip = _client_ip(request)
    key = f"webform:rate:ip:{ip}"
    count = await limiter.hit(key, RATE_LIMIT_PER_IP, RATE_LIMIT_WINDOW_SECONDS)
    if count > RATE_LIMIT_PER_IP:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="rate_limit_ip_exceeded",
            headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)},
        )


async def _enforce_customer_rate_limit(
    contact_value: str, limiter: RateLimiter
) -> None:
    key = f"webform:rate:customer:{contact_value.lower()}"
    count = await limiter.hit(key, RATE_LIMIT_PER_CUSTOMER, RATE_LIMIT_WINDOW_SECONDS)
    if count > RATE_LIMIT_PER_CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="rate_limit_customer_exceeded",
            headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)},
        )


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/api/webform",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=WebFormAccepted,
    dependencies=[Depends(csrf_double_submit), Depends(enforce_ip_rate_limit)],
    summary="Public web-form submission",
    responses={
        403: {"description": "CSRF token missing or mismatched"},
        422: {"description": "Validation failed"},
        429: {"description": "Rate limit exceeded"},
    },
)
async def submit_webform(
    request: Request,
    payload: WebFormRequest,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    publisher: Annotated[KafkaPublisher, Depends(get_kafka_publisher)],
    verifier: Annotated[
        Optional[RecaptchaVerifier], Depends(get_recaptcha_verifier)
    ] = None,
    x_correlation_id: Annotated[Optional[str], Header(alias=CORRELATION_HEADER)] = None,
) -> JSONResponse:
    """Validate, throttle, verify, and publish a web-form submission."""

    await _enforce_customer_rate_limit(payload.contact_value, limiter)

    # reCAPTCHA — verifier is None only in dev (no secret configured).
    if verifier is not None:
        if not payload.recaptcha_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="recaptcha_token_required",
            )
        try:
            score = await verifier.verify(payload.recaptcha_token, _client_ip(request))
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("recaptcha verification failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="recaptcha_verification_failed",
            ) from exc
        if score < RECAPTCHA_SCORE_THRESHOLD:
            logger.info(
                "recaptcha score below threshold: %.3f < %.2f",
                score,
                RECAPTCHA_SCORE_THRESHOLD,
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="recaptcha_score_too_low",
            )

    # Mint server-side identifiers. message_id doubles as the dedup key
    # consumed by T036 against the `processed_messages` table.
    message_id = uuid.uuid4()
    correlation_id = (
        uuid.UUID(x_correlation_id) if x_correlation_id else uuid.uuid4()
    )

    envelope = {
        "message_id": str(message_id),
        "correlation_id": str(correlation_id),
        "channel": "webform",
        "received_at": _utcnow_iso(),
        "client_ip": _client_ip(request),
        "user_agent": request.headers.get("user-agent", ""),
        "payload": {
            "name": payload.name,
            "contact_method": payload.contact_method,
            "contact_value": payload.contact_value,
            "category": payload.category,
            "message": payload.message,
        },
    }
    body = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    headers = [
        ("correlation_id", str(correlation_id).encode("utf-8")),
        ("message_id", str(message_id).encode("utf-8")),
        ("channel", b"webform"),
    ]

    try:
        await publisher.publish(
            INBOUND_WEBFORM_TOPIC,
            value=body,
            key=str(message_id).encode("utf-8"),
            headers=headers,
        )
    except Exception as exc:  # pragma: no cover - exercised by integration test
        logger.exception("kafka publish failed for message_id=%s", message_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="upstream_unavailable",
        ) from exc

    response = JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "message_id": str(message_id),
            "correlation_id": str(correlation_id),
            "status": "accepted",
        },
    )
    response.headers[CORRELATION_HEADER] = str(correlation_id)
    return response


def _utcnow_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


# Test/utility hooks: integration tests call these to install fakes.
def _override_rate_limiter(limiter: RateLimiter) -> None:
    global _RATE_LIMITER_SINGLETON
    _RATE_LIMITER_SINGLETON = limiter


def _override_kafka_publisher(publisher: KafkaPublisher) -> None:
    global _KAFKA_SINGLETON
    _KAFKA_SINGLETON = publisher


__all__ = [
    "router",
    "WebFormRequest",
    "WebFormAccepted",
    "RateLimiter",
    "KafkaPublisher",
    "RecaptchaVerifier",
    "INBOUND_WEBFORM_TOPIC",
    "RATE_LIMIT_PER_IP",
    "RATE_LIMIT_PER_CUSTOMER",
    "CSRF_COOKIE",
    "CSRF_HEADER",
    "CORRELATION_HEADER",
]
