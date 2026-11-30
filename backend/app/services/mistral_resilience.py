"""Shared tolerance helpers for transient LLM / OpenRouter API failures.

OpenRouter and upstream free-tier providers regularly return:
- 429 rate_limited / upstream rate-limited: per-model or per-minute quota.
- 5xx / timeouts during upstream provider incidents.
- 400 / 402 / 403 / 404 when a model ID is invalid, retired, has no endpoints,
  or requires paid credits — these are NOT transient and must fall through to
  another model (e.g. ``openrouter/free``).
- 401 when the API key is missing, invalid, or revoked — fatal, do not retry.

Stdlib only, so this module is importable without third-party dependencies.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_DEFAULT_HEADERS = {
    "X-Title": "Nerve Healthcare Assistant",
}
DEFAULT_CHAT_MODEL = "openrouter/free"
DEFAULT_EMBEDDING_MODEL = "nvidia/nemotron-3.5-embed-1b:free"

_RETIRED_CHAT_SLUGS = {
    "nvidia/llama-3.1-nemotron-70b-instruct:free",
}


def resolve_chat_model(settings) -> str:
    """Return a valid OpenRouter chat model ID (provider/model format).

    Falls back to 'openrouter/free' when settings still hold a legacy bare
    Mistral name (e.g. 'mistral-small-latest') or a retired free slug.
    """
    raw = (getattr(settings, "MISTRAL_MODEL", None) or "").strip()
    if not raw or "/" not in raw or raw in _RETIRED_CHAT_SLUGS:
        if raw and raw != DEFAULT_CHAT_MODEL:
            logger.warning(
                "Configured chat model '%s' is not an active OpenRouter model id; using '%s'",
                raw,
                DEFAULT_CHAT_MODEL,
            )
        return DEFAULT_CHAT_MODEL
    return raw


def resolve_embedding_model(settings) -> str:
    """Return a valid OpenRouter embedding model ID (provider/model format).

    Falls back to 'nvidia/nemotron-3.5-embed-1b:free' when settings still hold
    a legacy bare name like 'mistral-embed'.
    """
    raw = (getattr(settings, "MISTRAL_EMBEDDING_MODEL", None) or "").strip()
    if not raw or "/" not in raw:
        if raw and raw != DEFAULT_EMBEDDING_MODEL:
            logger.warning(
                "Configured embedding model '%s' is not a valid OpenRouter model id; using '%s'",
                raw,
                DEFAULT_EMBEDDING_MODEL,
            )
        return DEFAULT_EMBEDDING_MODEL
    return raw


# Substrings (checked against lowercased str(exc)) that indicate a transient
# failure worth retrying.
_RETRYABLE_MARKERS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "rate_limited",
    "rate limit",
    "rate-limit",
    "backend_out_of_capacity",
    "out_of_capacity",
    "capacity",
    "overloaded",
    "timeout",
    "timed out",
    "temporarily",
    "try again",
    "retry later",
    "provider returned error",
    "code:1300",
    'code":1300',
    "'1300'",
    '"1300"',
    "code:3505",
    'code":3505',
    "'3505'",
    '"3505',
    "3505",
    "1300",
)


def is_auth_error(exc: BaseException) -> bool:
    """True when the API key is missing, invalid, or unauthorized (HTTP 401)."""
    lowered = str(exc).lower()
    return (
        "401" in lowered
        or "invalid api key" in lowered
        or "invalid_api_key" in lowered
        or "no auth credentials" in lowered
        or "user not found" in lowered
        or "missing api key" in lowered
        or "api key is not configured" in lowered
        or "unauthorized" in lowered
    )


def is_tier_error(exc: BaseException) -> bool:
    """True when the requested model is unavailable, invalid, or requires paid credits.

    Covers both legacy Mistral errors and OpenRouter model-not-available /
    invalid-model / insufficient-credits failures so the caller can fall back
    to the next model in the list (such as ``openrouter/free``).
    """
    if is_auth_error(exc):
        return False
    msg = str(exc)
    lowered = msg.lower()
    return (
        "tier_not_allowed" in lowered
        or "1910" in msg
        or "402" in msg
        or "403" in msg
        or "404" in msg
        or "insufficient credits" in lowered
        or "requires more credits" in lowered
        or "not a valid model id" in lowered
        or "no endpoints found" in lowered
        or "model_not_found" in lowered
        or "model does not exist" in lowered
        or ("not found" in lowered and "model" in lowered)
    )


def is_retryable_mistral_error(exc: BaseException) -> bool:
    """True for transient errors (rate limits, capacity, 5xx, timeouts)."""
    if is_auth_error(exc) or is_tier_error(exc):
        return False
    lowered = str(exc).lower()
    return any(marker in lowered for marker in _RETRYABLE_MARKERS)


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 8.0) -> float:
    """Exponential backoff with a small jitter: 1s, 2s, 4s, ... capped."""
    return min(cap, base * (2 ** (attempt - 1))) + random.uniform(0, 0.5)


def call_with_retry(
    fn: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay: float = 1.0,
    cap: float = 8.0,
    what: str = "openrouter request",
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call ``fn`` retrying transient API failures with exponential backoff.

    Auth, tier/model, and non-transient errors are re-raised immediately
    without sleeping. After ``attempts`` failed tries the last error is raised.
    """
    last_err: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - must classify any SDK error
            last_err = exc
            if (
                is_auth_error(exc)
                or is_tier_error(exc)
                or attempt >= attempts
                or not is_retryable_mistral_error(exc)
            ):
                raise
            delay = backoff_delay(attempt, base_delay, cap)
            logger.warning(
                "%s failed (attempt %d/%d): %s. Retrying in %.1fs",
                what,
                attempt,
                attempts,
                exc,
                delay,
            )
            sleep(delay)
    assert last_err is not None  # for type-checkers; loop always raises or returns
    raise last_err


def user_facing_message(exc: BaseException) -> str:
    """Short, non-technical message safe to show in the chat UI."""
    if is_auth_error(exc):
        return (
            "The AI service API key is missing or invalid. "
            "Please set a valid OpenRouter API key in MISTRAL_API_KEY "
            "on Render and redeploy."
        )
    if is_tier_error(exc):
        return (
            "The configured AI model is not available on your OpenRouter account. "
            "Please set MISTRAL_MODEL to openrouter/free on Render and redeploy."
        )
    if is_retryable_mistral_error(exc):
        return (
            "The AI service is busy right now (rate limit / capacity). "
            "Please wait about 30 seconds and try again."
        )
    return (
        "The AI service returned an unexpected error. "
        "Please try again in a moment. If it keeps failing, check that "
        "MISTRAL_API_KEY is a valid OpenRouter key and MISTRAL_MODEL is set "
        "to openrouter/free."
    )
