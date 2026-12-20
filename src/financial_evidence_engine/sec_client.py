"""Synchronous SEC EDGAR HTTP client for evidence retrieval.

Scope and limitations:
- Synchronous and single-instance: not thread-safe and not a distributed rate limiter.
- Request-completion-based rate limiting: ``_last_request_at`` is recorded after
  each HTTP attempt completes or fails, rather than at request dispatch. As a
  result, consecutive requests are separated by at least ``min_interval_seconds``
  of idle time *plus* request duration (e.g. a 0.8s request with a 1.0s interval
  spaces request starts by ~1.8s), trading throughput for conservative SEC
  rate-limit compliance.
- HTTPX timeouts are phase-specific (connect, read, write, pool), not a total
  wall-clock deadline across an entire request or retry sequence.
- ``SECResponse.content`` holds decoded HTTP response-body bytes (after HTTP
  transport content decoding such as gzip/deflate), bounded by
  ``max_response_bytes`` (64 MiB by default), not compressed wire bytes.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, NoReturn, Self
from urllib.parse import urlsplit, urlunsplit

import httpx

APPROVED_SEC_HOSTS: frozenset[str] = frozenset({"data.sec.gov", "www.sec.gov"})
MIN_REQUEST_INTERVAL_SECONDS: float = 1.0
MAX_ALLOWED_ATTEMPTS: int = 3
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
DEFAULT_TIMEOUT: httpx.Timeout = httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)
DEFAULT_MAX_RESPONSE_BYTES: int = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class SECResponse:
    """Retrieved SEC JSON payload and its provenance metadata.

    Immutability is shallow: attributes cannot be reassigned, but mutable
    containers inside ``data`` (such as dicts or lists) can still be mutated.
    ``content`` (decoded HTTP response-body bytes) and ``sha256`` are the
    authoritative evidence; ``data`` is a convenience representation.
    """

    content: bytes
    data: Any
    source_url: str
    retrieved_at: datetime
    sha256: str


class SECClientError(Exception):
    """Base structured exception for all SEC client failures."""

    def __init__(
        self,
        message: str,
        *,
        url: str | None = None,
        status_code: int | None = None,
        attempt: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.url = url
        self.status_code = status_code
        self.attempt = attempt


class SECValidationError(SECClientError):
    """Raised when client configuration or a target URL fails validation."""


class SECTransportError(SECClientError):
    """Raised when network or timeout errors exhaust retry attempts."""


class SECHTTPError(SECClientError):
    """Raised when the SEC server returns a non-200 HTTP error status."""


class SECRedirectError(SECHTTPError):
    """Raised when the SEC server returns an unexpected 3xx redirect response."""

    def __init__(
        self,
        message: str,
        *,
        url: str | None = None,
        status_code: int | None = None,
        attempt: int | None = None,
        location: str | None = None,
    ) -> None:
        super().__init__(message, url=url, status_code=status_code, attempt=attempt)
        self.location = location


class SECMalformedResponseError(SECClientError):
    """Raised when a 200 response body is not valid UTF-8 or strict JSON."""


class SECResponseTooLargeError(SECClientError):
    """Raised when a decoded HTTP response body exceeds ``max_response_bytes``."""

    def __init__(
        self,
        message: str,
        *,
        url: str | None = None,
        status_code: int | None = None,
        attempt: int | None = None,
        max_bytes: int | None = None,
        received_bytes: int | None = None,
    ) -> None:
        super().__init__(message, url=url, status_code=status_code, attempt=attempt)
        self.max_bytes = max_bytes
        self.received_bytes = received_bytes


def _require_finite_float(value: float, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SECValidationError(f"{name} must be a finite number")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise SECValidationError(f"{name} must be finite")
    return numeric


def _validate_timeout(timeout: httpx.Timeout) -> httpx.Timeout:
    if not isinstance(timeout, httpx.Timeout):
        raise SECValidationError("timeout must be an httpx.Timeout instance")
    for phase_name, phase_value in (
        ("connect", timeout.connect),
        ("read", timeout.read),
        ("write", timeout.write),
        ("pool", timeout.pool),
    ):
        if phase_value is None:
            raise SECValidationError(f"timeout.{phase_name} must be explicitly set")
        numeric = _require_finite_float(phase_value, name=f"timeout.{phase_name}")
        if numeric <= 0.0:
            raise SECValidationError(f"timeout.{phase_name} must be greater than 0")
    return timeout


def _validate_allowed_hosts(allowed_hosts: Collection[str]) -> frozenset[str]:
    if isinstance(allowed_hosts, str | bytes):
        raise SECValidationError("allowed_hosts must be a collection of hostnames")
    normalized: set[str] = set()
    for host in allowed_hosts:
        if not isinstance(host, str):
            raise SECValidationError("allowed_hosts entries must be strings")
        candidate = host.strip().lower()
        if not candidate:
            raise SECValidationError("allowed_hosts entries must be non-empty")
        normalized.add(candidate)
    if not normalized:
        raise SECValidationError("allowed_hosts must not be empty")
    disallowed = normalized - APPROVED_SEC_HOSTS
    if disallowed:
        joined = ", ".join(sorted(disallowed))
        raise SECValidationError(f"allowed_hosts cannot expand beyond approved SEC hosts: {joined}")
    return frozenset(normalized)


def _validate_url(url: str, allowed_hosts: frozenset[str]) -> str:
    if not isinstance(url, str) or not url or url != url.strip():
        raise SECValidationError("URL must be a non-empty string without outer whitespace", url=url)
    if not url.isascii():
        raise SECValidationError("URL must contain only ASCII characters", url=url)
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise SECValidationError(
            "URL contains whitespace or control characters",
            url=url,
        )
    if "\\" in url:
        raise SECValidationError("URL backslashes are not permitted", url=url)
    if "#" in url:
        raise SECValidationError("URL fragments are not permitted", url=url)

    try:
        parsed = urlsplit(url)
        port = parsed.port
        httpx_raw = httpx.URL(url)
    except (ValueError, httpx.InvalidURL) as exc:
        raise SECValidationError(f"Malformed URL: {exc}", url=url) from exc

    if parsed.scheme.lower() != "https" or httpx_raw.scheme != "https":
        raise SECValidationError("Only HTTPS URLs are permitted", url=url)
    if (
        parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
        or httpx_raw.userinfo != b""
    ):
        raise SECValidationError("URL credentials are not permitted", url=url)
    if port is not None and port != 443:
        raise SECValidationError(f"Explicit port {port} is not permitted", url=url)
    if httpx_raw.port not in (None, 443):
        raise SECValidationError(f"Explicit port {httpx_raw.port} is not permitted", url=url)

    hostname = (parsed.hostname or "").lower()
    if not hostname or hostname not in allowed_hosts:
        raise SECValidationError(
            f"Host '{hostname or '<missing>'}' is not in the approved SEC allowlist",
            url=url,
        )
    # Require netloc to match host or host:443 strictly (rejects trailing dots, empty ':', etc.).
    if parsed.netloc.lower() not in {hostname, f"{hostname}:443"} or httpx_raw.host != hostname:
        raise SECValidationError("Ambiguous host or authority representation", url=url)

    canonical_path = parsed.path or "/"
    if any(segment in {".", ".."} for segment in canonical_path.split("/")):
        raise SECValidationError("URL dot-segments are not permitted", url=url)

    canonical_url = urlunsplit(("https", hostname, canonical_path, parsed.query, ""))
    try:
        httpx_canonical = httpx.URL(canonical_url)
    except httpx.InvalidURL as exc:
        raise SECValidationError(f"Malformed canonical URL: {exc}", url=url) from exc

    if (
        httpx_canonical.scheme != "https"
        or httpx_canonical.host != hostname
        or httpx_canonical.port is not None
        or httpx_canonical.userinfo != b""
        or httpx_canonical.fragment != ""
        or httpx_raw.path != httpx_canonical.path
        or httpx_raw.query != httpx_canonical.query
    ):
        raise SECValidationError(
            "URL parser and HTTP client disagree on destination",
            url=url,
        )

    return canonical_url


def _parse_retry_after(header_value: str | None, now: datetime) -> float | None:
    if header_value is None:
        return None
    stripped = header_value.strip()
    if not stripped:
        return None

    if re.fullmatch(r"\d+(?:\.\d+)?", stripped):
        seconds = float(stripped)
        return seconds if math.isfinite(seconds) else math.inf

    try:
        target_dt = parsedate_to_datetime(stripped)
    except (TypeError, ValueError, OverflowError):
        return None

    if target_dt is None:
        return None
    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=UTC)

    now_utc = now.astimezone(UTC)
    try:
        target_utc = target_dt.astimezone(UTC)
    except OverflowError:
        # Negative UTC offset overflows datetime.max (far future); positive overflows datetime.min.
        offset = target_dt.utcoffset()
        if offset is not None and offset < timedelta(0):
            return math.inf
        return 0.0

    delta = (target_utc - now_utc).total_seconds()
    return max(0.0, delta)


def _reject_nonstandard_json_constant(value: str) -> NoReturn:
    raise ValueError(f"Nonstandard JSON constant is not allowed: {value}")


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON object key is not allowed: {key!r}")
        result[key] = value
    return result


def _parse_finite_json_float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError(f"Non-finite JSON float is not allowed: {raw!r}")
    return value


class SECClient:
    """Synchronous, single-instance HTTP client for approved SEC data endpoints.

    Uses request-completion-based rate limiting, recording the timestamp after
    each HTTP attempt finishes or fails before enforcing ``min_interval_seconds``.
    """

    def __init__(
        self,
        user_agent: str,
        *,
        allowed_hosts: Collection[str] = APPROVED_SEC_HOSTS,
        min_interval_seconds: float = MIN_REQUEST_INTERVAL_SECONDS,
        max_attempts: int = MAX_ALLOWED_ATTEMPTS,
        base_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 8.0,
        max_retry_after_seconds: float = 60.0,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if (
            not isinstance(user_agent, str)
            or not user_agent.strip()
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in user_agent)
        ):
            raise SECValidationError("user_agent must be a non-empty identifying header string")

        self._allowed_hosts = _validate_allowed_hosts(allowed_hosts)
        interval = _require_finite_float(min_interval_seconds, name="min_interval_seconds")
        if interval < MIN_REQUEST_INTERVAL_SECONDS:
            raise SECValidationError(
                f"min_interval_seconds must be at least {MIN_REQUEST_INTERVAL_SECONDS}"
            )

        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int):
            raise SECValidationError("max_attempts must be an integer")
        if not (1 <= max_attempts <= MAX_ALLOWED_ATTEMPTS):
            raise SECValidationError(f"max_attempts must be between 1 and {MAX_ALLOWED_ATTEMPTS}")

        base_backoff = _require_finite_float(base_backoff_seconds, name="base_backoff_seconds")
        max_backoff = _require_finite_float(max_backoff_seconds, name="max_backoff_seconds")
        if base_backoff <= 0.0:
            raise SECValidationError("base_backoff_seconds must be greater than 0")
        if max_backoff < base_backoff:
            raise SECValidationError(
                "max_backoff_seconds must be greater than or equal to base_backoff_seconds"
            )

        max_retry_after = _require_finite_float(
            max_retry_after_seconds, name="max_retry_after_seconds"
        )
        if max_retry_after < 0.0:
            raise SECValidationError("max_retry_after_seconds must be non-negative")

        if isinstance(max_response_bytes, bool) or not isinstance(max_response_bytes, int):
            raise SECValidationError("max_response_bytes must be an integer")
        if max_response_bytes <= 0:
            raise SECValidationError("max_response_bytes must be greater than 0")

        validated_timeout = _validate_timeout(timeout)

        self._min_interval_seconds = interval
        self._max_attempts = max_attempts
        self._base_backoff_seconds = base_backoff
        self._max_backoff_seconds = max_backoff
        self._max_retry_after_seconds = max_retry_after
        self._max_response_bytes = max_response_bytes
        self._monotonic = monotonic
        self._sleep = sleep
        self._now = now
        self._last_request_at: float | None = None

        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent.strip(),
                "Accept": "application/json",
            },
            timeout=validated_timeout,
            follow_redirects=False,
            transport=transport,
        )

    def close(self) -> None:
        """Close the underlying HTTPX client and its connection pool."""
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _capture_utc_now(self, *, url: str) -> datetime:
        current = self._now()
        if not isinstance(current, datetime) or current.tzinfo is None:
            raise SECValidationError(
                "now() must return a timezone-aware datetime",
                url=url,
            )
        return current.astimezone(UTC)

    def _wait_for_rate_limit(self) -> None:
        if self._last_request_at is not None:
            elapsed = self._monotonic() - self._last_request_at
            remaining = self._min_interval_seconds - elapsed
            if remaining > 0.0:
                self._sleep(remaining)

    def _compute_backoff(self, attempt: int) -> float:
        return min(
            self._max_backoff_seconds,
            self._base_backoff_seconds * (2 ** (attempt - 1)),
        )

    def _compute_retry_wait(
        self,
        response: httpx.Response,
        *,
        attempt: int,
        url: str,
        now: datetime,
    ) -> float:
        backoff = self._compute_backoff(attempt)
        retry_after = _parse_retry_after(response.headers.get("Retry-After"), now)
        if retry_after is None:
            return backoff
        if retry_after > self._max_retry_after_seconds:
            delay_label = (
                "an unbounded Retry-After delay"
                if math.isinf(retry_after)
                else f"Retry-After delay of {retry_after:.2f}s"
            )
            raise SECHTTPError(
                f"{delay_label} exceeds limit of {self._max_retry_after_seconds:.2f}s",
                url=url,
                status_code=response.status_code,
                attempt=attempt,
            )
        return max(backoff, retry_after)

    def _read_bounded_body(
        self,
        response: httpx.Response,
        *,
        url: str,
        attempt: int,
    ) -> bytes:
        content_encoding = (response.headers.get("Content-Encoding") or "").strip().lower()
        if not content_encoding or content_encoding == "identity":
            raw_length = response.headers.get("Content-Length")
            if raw_length is not None:
                try:
                    declared_length = int(raw_length.strip())
                except ValueError:
                    declared_length = None
                if declared_length is not None and declared_length > self._max_response_bytes:
                    raise SECResponseTooLargeError(
                        f"Response Content-Length ({declared_length} bytes) exceeds limit of "
                        f"{self._max_response_bytes} bytes",
                        url=url,
                        status_code=response.status_code,
                        attempt=attempt,
                        max_bytes=self._max_response_bytes,
                        received_bytes=declared_length,
                    )

        buffer = bytearray()
        for chunk in response.iter_bytes():
            if not chunk:
                continue
            next_size = len(buffer) + len(chunk)
            if next_size > self._max_response_bytes:
                raise SECResponseTooLargeError(
                    f"Decoded response body exceeded limit of {self._max_response_bytes} bytes",
                    url=url,
                    status_code=response.status_code,
                    attempt=attempt,
                    max_bytes=self._max_response_bytes,
                    received_bytes=next_size,
                )
            buffer.extend(chunk)
        return bytes(buffer)

    def _build_sec_response(
        self,
        *,
        content: bytes,
        source_url: str,
        status_code: int,
        url: str,
        attempt: int,
        retrieved_at: datetime,
    ) -> SECResponse:
        # Hash the complete decoded body before strict UTF-8 / JSON decoding.
        sha256 = hashlib.sha256(content).hexdigest()

        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SECMalformedResponseError(
                f"Response body is not valid UTF-8: {exc}",
                url=url,
                status_code=status_code,
                attempt=attempt,
            ) from exc

        try:
            data = json.loads(
                text,
                parse_constant=_reject_nonstandard_json_constant,
                parse_float=_parse_finite_json_float,
                object_pairs_hook=_reject_duplicate_json_keys,
            )
        except (json.JSONDecodeError, ValueError) as exc:
            raise SECMalformedResponseError(
                f"Response body is not valid strict JSON: {exc}",
                url=url,
                status_code=status_code,
                attempt=attempt,
            ) from exc

        return SECResponse(
            content=content,
            data=data,
            source_url=source_url,
            retrieved_at=retrieved_at,
            sha256=sha256,
        )

    def get_json(self, url: str) -> SECResponse:
        """Fetch and strictly parse JSON from an approved HTTPS SEC URL."""
        validated_url = _validate_url(url, self._allowed_hosts)
        if self._client.is_closed:
            raise SECClientError("SECClient is closed", url=validated_url)

        for attempt in range(1, self._max_attempts + 1):
            self._wait_for_rate_limit()
            wait_seconds: float | None = None
            content: bytes | None = None
            source_url = validated_url
            retrieved_at: datetime | None = None

            try:
                with self._client.stream("GET", validated_url) as response:
                    status = response.status_code

                    if status == 200:
                        content = self._read_bounded_body(
                            response,
                            url=validated_url,
                            attempt=attempt,
                        )
                        retrieved_at = self._capture_utc_now(url=validated_url)
                        source_url = str(response.url)
                    elif 300 <= status < 400:
                        location = response.headers.get("Location")
                        raise SECRedirectError(
                            f"Unexpected redirect status {status}",
                            url=validated_url,
                            status_code=status,
                            attempt=attempt,
                            location=location,
                        )
                    elif status in RETRYABLE_STATUS_CODES:
                        if attempt == self._max_attempts:
                            raise SECHTTPError(
                                f"HTTP {status} after {attempt} attempt(s)",
                                url=validated_url,
                                status_code=status,
                                attempt=attempt,
                            )
                        now_utc = self._capture_utc_now(url=validated_url)
                        wait_seconds = self._compute_retry_wait(
                            response,
                            attempt=attempt,
                            url=validated_url,
                            now=now_utc,
                        )
                    else:
                        raise SECHTTPError(
                            f"Non-retryable HTTP status {status}",
                            url=validated_url,
                            status_code=status,
                            attempt=attempt,
                        )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt == self._max_attempts:
                    raise SECTransportError(
                        f"Transport error after {attempt} attempt(s): {exc}",
                        url=validated_url,
                        attempt=attempt,
                    ) from exc
                wait_seconds = self._compute_backoff(attempt)
            finally:
                self._last_request_at = self._monotonic()

            if content is not None:
                assert retrieved_at is not None
                return self._build_sec_response(
                    content=content,
                    source_url=source_url,
                    status_code=200,
                    url=validated_url,
                    attempt=attempt,
                    retrieved_at=retrieved_at,
                )

            if wait_seconds is not None:
                self._sleep(wait_seconds)

        raise AssertionError("Unreachable: attempt loop always returns or raises")
