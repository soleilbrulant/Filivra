"""Unit tests for SECClient using httpx.MockTransport and a deterministic fake clock."""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import math
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from financial_evidence_engine import (
    APPROVED_SEC_HOSTS,
    DEFAULT_MAX_RESPONSE_BYTES,
    DEFAULT_TIMEOUT,
    SECClient,
    SECClientError,
    SECHTTPError,
    SECMalformedResponseError,
    SECRedirectError,
    SECResponse,
    SECResponseTooLargeError,
    SECTransportError,
    SECValidationError,
)


class FakeClock:
    """Deterministic monotonic + UTC clock for instant retry and rate-limit tests."""

    def __init__(self, start_utc: datetime | None = None) -> None:
        self.monotonic_time = 0.0
        self.utc_time = start_utc or datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.monotonic_time

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.monotonic_time += seconds
        self.utc_time += timedelta(seconds=seconds)

    def now(self) -> datetime:
        return self.utc_time


def _make_client(
    handler: object,
    *,
    clock: FakeClock | None = None,
    user_agent: str = "FinancialEvidenceEngine research@example.com",
    **kwargs: object,
) -> tuple[SECClient, FakeClock]:
    fake_clock = clock or FakeClock()
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    client = SECClient(
        user_agent=user_agent,
        transport=transport,
        monotonic=fake_clock.monotonic,
        sleep=fake_clock.sleep,
        now=fake_clock.now,
        **kwargs,  # type: ignore[arg-type]
    )
    return client, fake_clock


# ---------------------------------------------------------------------------
# Configuration validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_ua", ["", "   ", "\t\n", "Bad\r\nAgent"])
def test_rejects_invalid_user_agent(bad_ua: str) -> None:
    with pytest.raises(SECValidationError):
        SECClient(user_agent=bad_ua)


def test_allows_narrowing_approved_hosts_but_rejects_expansion() -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True}))
    narrowed = SECClient(
        user_agent="FinancialEvidenceEngine research@example.com",
        allowed_hosts={"data.sec.gov"},
        transport=transport,
    )
    with narrowed:
        resp = narrowed.get_json("https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json")
        assert resp.data == {"ok": True}
        with pytest.raises(SECValidationError):
            narrowed.get_json("https://www.sec.gov/files/company_tickers.json")

    with pytest.raises(SECValidationError):
        SECClient(
            user_agent="FinancialEvidenceEngine research@example.com",
            allowed_hosts={"data.sec.gov", "evil.example.com"},
        )

    with pytest.raises(SECValidationError):
        SECClient(
            user_agent="FinancialEvidenceEngine research@example.com",
            allowed_hosts=set(),
        )


@pytest.mark.parametrize(
    "bad_hosts",
    [
        "data.sec.gov",
        b"data.sec.gov",
        ["data.sec.gov", 123],
        ["   "],
    ],
)
def test_rejects_invalid_allowed_hosts_configuration(bad_hosts: object) -> None:
    with pytest.raises(SECValidationError):
        SECClient(
            user_agent="FinancialEvidenceEngine research@example.com",
            allowed_hosts=bad_hosts,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("bad_limit", [0, -1, True, 1.5])
def test_rejects_invalid_max_response_bytes(bad_limit: object) -> None:
    with pytest.raises(SECValidationError):
        SECClient(
            user_agent="FinancialEvidenceEngine research@example.com",
            max_response_bytes=bad_limit,  # type: ignore[arg-type]
        )


def test_default_max_response_bytes_is_64_mib() -> None:
    assert DEFAULT_MAX_RESPONSE_BYTES == 64 * 1024 * 1024


def test_enforces_hard_rate_limit_and_attempt_bounds() -> None:
    with pytest.raises(SECValidationError):
        SECClient("Test research@example.com", min_interval_seconds=0.99)
    with pytest.raises(SECValidationError):
        SECClient("Test research@example.com", max_attempts=0)
    with pytest.raises(SECValidationError):
        SECClient("Test research@example.com", max_attempts=4)
    with pytest.raises(SECValidationError):
        SECClient("Test research@example.com", max_attempts=True)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_interval_seconds": math.nan},
        {"min_interval_seconds": math.inf},
        {"base_backoff_seconds": 0.0},
        {"base_backoff_seconds": -1.0},
        {"base_backoff_seconds": math.nan},
        {"base_backoff_seconds": 4.0, "max_backoff_seconds": 2.0},
        {"max_backoff_seconds": math.inf},
        {"max_retry_after_seconds": -0.5},
        {"max_retry_after_seconds": math.nan},
        {"timeout": httpx.Timeout(None)},
        {"timeout": httpx.Timeout(connect=0.0, read=5.0, write=5.0, pool=5.0)},
        {"timeout": httpx.Timeout(connect=5.0, read=math.inf, write=5.0, pool=5.0)},
    ],
)
def test_rejects_non_finite_and_inconsistent_numeric_config(kwargs: dict[str, object]) -> None:
    with pytest.raises(SECValidationError):
        SECClient("Test research@example.com", **kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# URL validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        " https://data.sec.gov/api/test.json",
        "http://data.sec.gov/api/test.json",
        "ftp://data.sec.gov/api/test.json",
        "https://example.com/api/test.json",
        "https://sub.data.sec.gov/api/test.json",
        "https://user:pass@data.sec.gov/api/test.json",
        "https://user@data.sec.gov/api/test.json",
        "https://data.sec.gov:8443/api/test.json",
        "https://data.sec.gov:abc/api/test.json",
        "https://data.sec.gov/api/test.json#section",
        "https://data.sec.gov/api/test.json#",
        "https://data.sec.gov/api\ntest.json",
        "https://data.sec.gov/api test.json",
        "https://data.sec.gov\\@evil.com/test.json",
        "https://data.sec.gov/api\\test.json",
        "https://data.sec.gov/api/../secret.json",
        "https://data.sec.gov/./test.json",
        "https://data.sec.gov./api/test.json",
        "https://data.sec.gov:/api/test.json",
        "https://d\uff41ta.sec.gov/api/test.json",
        "/api/test.json",
    ],
)
def test_rejects_disallowed_or_malformed_urls_before_network(bad_url: str) -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    client, _ = _make_client(handler)
    with client, pytest.raises(SECValidationError):
        client.get_json(bad_url)
    assert called is False


def test_dispatches_normalized_validated_url_and_user_agent() -> None:
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        return httpx.Response(200, json={"cik": "0000320193"})

    client, _ = _make_client(handler, user_agent="  EvidenceBot admin@example.com  ")
    with client:
        resp = client.get_json("HTTPS://DATA.SEC.GOV:443/api/xbrl/companyfacts/CIK0000320193.json")

    assert len(seen_requests) == 1
    req = seen_requests[0]
    assert str(req.url) == "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"
    assert req.headers["User-Agent"] == "EvidenceBot admin@example.com"
    assert resp.source_url == "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"


def test_normalizes_root_path_and_preserves_query_strings() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    client, _ = _make_client(handler)
    with client:
        r1 = client.get_json("https://data.sec.gov")
        r2 = client.get_json("https://data.sec.gov/api/test.json?cik=0000320193&format=json")

    assert seen_urls == [
        "https://data.sec.gov/",
        "https://data.sec.gov/api/test.json?cik=0000320193&format=json",
    ]
    assert r1.source_url == "https://data.sec.gov/"
    assert r2.source_url == "https://data.sec.gov/api/test.json?cik=0000320193&format=json"


# ---------------------------------------------------------------------------
# Success payload, evidence hashing, timestamp, and dataclass behavior
# ---------------------------------------------------------------------------


def test_success_returns_bytes_parsed_json_url_timestamp_and_sha256() -> None:
    raw_bytes = b'{"entityName":"Apple Inc.","revenue":123}'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=raw_bytes, headers={"Content-Type": "application/json"})

    clock = FakeClock(datetime(2026, 12, 12, 18, 30, 0, tzinfo=UTC))
    client, _ = _make_client(handler, clock=clock)
    with client:
        result = client.get_json("https://data.sec.gov/submissions/CIK0000320193.json")

    assert isinstance(result, SECResponse)
    assert result.content == raw_bytes
    assert result.data == {"entityName": "Apple Inc.", "revenue": 123}
    assert result.source_url == "https://data.sec.gov/submissions/CIK0000320193.json"
    assert result.retrieved_at == datetime(2026, 12, 12, 18, 30, 0, tzinfo=UTC)
    assert result.retrieved_at.tzinfo == UTC
    assert result.sha256 == hashlib.sha256(raw_bytes).hexdigest()

    # Frozen dataclass prevents attribute reassignment (shallow immutability).
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.sha256 = "tampered"  # type: ignore[misc]


def test_mutating_parsed_data_preserves_authoritative_bytes_and_hash() -> None:
    raw_bytes = b'{"company":{"revenue":100},"items":[1,2]}'
    expected_sha = hashlib.sha256(raw_bytes).hexdigest()
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=raw_bytes))

    client = SECClient(user_agent="Test research@example.com", transport=transport)
    with client:
        result = client.get_json("https://data.sec.gov/submissions/CIK0000320193.json")

    result.data["company"]["revenue"] = 999
    result.data["items"].append(3)

    assert result.content == raw_bytes
    assert result.sha256 == expected_sha


def test_accepts_top_level_json_array_and_finite_int_float_types() -> None:
    raw_bytes = b'[1, -0.0, 3.14, 1e100, {"flag": true}]'
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=raw_bytes))

    client = SECClient(user_agent="Test research@example.com", transport=transport)
    with client:
        result = client.get_json("https://data.sec.gov/array.json")

    assert isinstance(result.data, list)
    assert isinstance(result.data[0], int)
    assert isinstance(result.data[2], float)
    assert result.data == [1, -0.0, 3.14, 1e100, {"flag": True}]


@pytest.mark.parametrize(
    "bad_now",
    [
        lambda: datetime(2026, 12, 12, 12, 0, 0),
        lambda: "2026-12-12T12:00:00Z",
    ],
)
def test_rejects_naive_or_non_datetime_from_now_callback(bad_now: object) -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True}))
    client = SECClient(
        user_agent="Test research@example.com",
        transport=transport,
        now=bad_now,  # type: ignore[arg-type]
    )
    with client, pytest.raises(SECValidationError):
        client.get_json("https://data.sec.gov/test.json")


def test_hashes_decompressed_response_body_bytes() -> None:
    uncompressed = b'{"compressed":true,"value":42}'
    compressed = gzip.compress(uncompressed)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=compressed,
            headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
        )

    client, _ = _make_client(handler)
    with client:
        result = client.get_json("https://www.sec.gov/files/company_tickers.json")

    assert result.content == uncompressed
    assert result.sha256 == hashlib.sha256(uncompressed).hexdigest()
    assert result.sha256 != hashlib.sha256(compressed).hexdigest()


def test_timestamp_captured_immediately_after_response_receipt() -> None:
    call_times = iter(
        [
            datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC),
            datetime(2026, 12, 12, 10, 0, 5, tzinfo=UTC),
        ]
    )
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=b'{"a":1}'))
    client = SECClient(
        user_agent="Test research@example.com",
        transport=transport,
        now=lambda: next(call_times),
    )
    with client:
        result = client.get_json("https://data.sec.gov/test.json")
    assert result.retrieved_at == datetime(2026, 12, 12, 10, 0, 0, tzinfo=UTC)


def test_context_manager_closes_underlying_client() -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True}))
    client = SECClient(user_agent="Test research@example.com", transport=transport)
    with client as active:
        assert active._client.is_closed is False
        active.get_json("https://data.sec.gov/a.json")
    assert client._client.is_closed is True
    with pytest.raises(SECClientError):
        client.get_json("https://data.sec.gov/a.json")


def test_explicit_timeouts_configured() -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={}))
    client = SECClient(user_agent="Test research@example.com", transport=transport)
    with client:
        assert client._client.timeout == DEFAULT_TIMEOUT


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


def test_rate_limits_consecutive_requests_to_one_per_second() -> None:
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"path": request.url.path})

    client, _ = _make_client(handler, clock=clock)
    with client:
        client.get_json("https://data.sec.gov/one.json")
        assert clock.sleeps == []

        # Second call immediately after: sleeps full 1.0s.
        client.get_json("https://data.sec.gov/two.json")
        assert clock.sleeps == [1.0]

        # Advance 0.4s manually: third call only sleeps remaining 0.6s.
        clock.monotonic_time += 0.4
        client.get_json("https://data.sec.gov/three.json")
        assert clock.sleeps == [1.0, pytest.approx(0.6)]

        # Advance >= 1.0s: no sleep needed.
        clock.monotonic_time += 1.5
        client.get_json("https://data.sec.gov/four.json")
        assert len(clock.sleeps) == 2


def test_completion_based_rate_limiting_measures_from_request_completion() -> None:
    clock = FakeClock()

    def slow_handler(request: httpx.Request) -> httpx.Response:
        # Simulate a 0.8s network call finishing at monotonic_time + 0.8s.
        clock.monotonic_time += 0.8
        return httpx.Response(200, json={"ok": True})

    client, _ = _make_client(slow_handler, clock=clock)
    with client:
        client.get_json("https://data.sec.gov/one.json")
        # Immediate next call still sleeps the full 1.0s after completion (1.8s between starts).
        client.get_json("https://data.sec.gov/two.json")

    assert clock.sleeps == [1.0]
    assert clock.monotonic_time == pytest.approx(2.6)


# ---------------------------------------------------------------------------
# Retries, exponential backoff, and Retry-After handling
# ---------------------------------------------------------------------------


def test_retries_transport_timeout_up_to_three_attempts_then_succeeds() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json={"recovered": True})

    client, clock = _make_client(handler)
    with client:
        resp = client.get_json("https://data.sec.gov/test.json")

    assert attempts == 3
    assert resp.data == {"recovered": True}
    assert clock.sleeps == [1.0, 2.0]


def test_exhausting_transport_retries_raises_sec_transport_error() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError("connection refused", request=request)

    client, clock = _make_client(handler)
    with client, pytest.raises(SECTransportError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 3
    assert exc_info.value.attempt == 3
    assert exc_info.value.url == "https://data.sec.gov/test.json"
    assert isinstance(exc_info.value.__cause__, httpx.ConnectError)
    assert clock.sleeps == [1.0, 2.0]


@pytest.mark.parametrize("status_code", [429, 500, 502, 503, 504])
def test_retries_transient_http_statuses_with_bounded_backoff(status_code: int) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code)

    client, clock = _make_client(
        handler,
        base_backoff_seconds=2.0,
        max_backoff_seconds=3.0,
    )
    with client, pytest.raises(SECHTTPError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 3
    assert exc_info.value.status_code == status_code
    assert exc_info.value.attempt == 3
    assert clock.sleeps == [2.0, 3.0]


def test_respects_numeric_retry_after_header() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        return httpx.Response(200, json={"ok": True})

    client, clock = _make_client(handler)
    with client:
        resp = client.get_json("https://data.sec.gov/test.json")

    assert attempts == 2
    assert resp.data == {"ok": True}
    assert clock.sleeps == [5.0]


def test_respects_http_date_retry_after_header() -> None:
    attempts = 0
    clock = FakeClock(datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC))

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, headers={"Retry-After": "Sat, 12 Dec 2026 12:00:07 GMT"})
        return httpx.Response(200, json={"ok": True})

    client, _ = _make_client(handler, clock=clock)
    with client:
        resp = client.get_json("https://data.sec.gov/test.json")

    assert attempts == 2
    assert resp.data == {"ok": True}
    assert clock.sleeps == [7.0]


@pytest.mark.parametrize("bad_header", ["invalid-date", "-5", "NaN", "Infinity", "1_000", ""])
def test_invalid_retry_after_falls_back_to_exponential_backoff(bad_header: str) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": bad_header})
        return httpx.Response(200, json={"ok": True})

    client, clock = _make_client(handler)
    with client:
        client.get_json("https://data.sec.gov/test.json")

    assert clock.sleeps == [1.0]


def test_retry_after_exceeding_limit_terminates_immediately() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, headers={"Retry-After": "120"})

    client, clock = _make_client(handler, max_retry_after_seconds=60.0)
    with client, pytest.raises(SECHTTPError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 1
    assert exc_info.value.status_code == 429
    assert exc_info.value.attempt == 1
    assert clock.sleeps == []


@pytest.mark.parametrize(
    "excessive_header",
    [
        "9" * 400,
        "1" + "0" * 5000,
        "Fri, 31 Dec 9999 23:59:59 GMT",
        "Fri, 31 Dec 9999 23:59:59 -0500",
    ],
)
def test_excessive_numeric_and_overflow_http_date_retry_after_fail_without_early_retry(
    excessive_header: str,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, headers={"Retry-After": excessive_header})

    client, clock = _make_client(handler, max_retry_after_seconds=60.0)
    with client, pytest.raises(SECHTTPError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 1
    assert exc_info.value.status_code == 429
    assert clock.sleeps == []


def test_past_http_date_retry_after_clamps_to_zero_and_uses_backoff() -> None:
    attempts = 0
    clock = FakeClock(datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC))

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, headers={"Retry-After": "Sat, 12 Dec 2026 11:55:00 GMT"})
        return httpx.Response(200, json={"ok": True})

    client, _ = _make_client(handler, clock=clock, base_backoff_seconds=1.5)
    with client:
        resp = client.get_json("https://data.sec.gov/test.json")

    assert attempts == 2
    assert resp.data == {"ok": True}
    assert clock.sleeps == [1.5]


def test_retry_never_sleeps_less_than_server_retry_after_or_backoff() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "0.5"})
        return httpx.Response(200, json={"ok": True})

    client, clock = _make_client(handler, base_backoff_seconds=2.0)
    with client:
        resp = client.get_json("https://data.sec.gov/test.json")

    assert attempts == 2
    assert resp.data == {"ok": True}
    assert clock.sleeps == [2.0]


def test_mixed_retry_sequence_http_then_transport_then_success() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503)
        if attempts == 2:
            raise httpx.ReadTimeout("read timed out", request=request)
        return httpx.Response(200, json={"ok": True})

    client, clock = _make_client(handler)
    with client:
        resp = client.get_json("https://data.sec.gov/test.json")

    assert attempts == 3
    assert resp.data == {"ok": True}
    assert clock.sleeps == [1.0, 2.0]


def test_mixed_retry_sequence_http_then_redirect_stops_immediately() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429)
        return httpx.Response(302, headers={"Location": "https://www.sec.gov/other.json"})

    client, clock = _make_client(handler)
    with client, pytest.raises(SECRedirectError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 2
    assert exc_info.value.attempt == 2
    assert clock.sleeps == [1.0]


# ---------------------------------------------------------------------------
# Non-retryable statuses, redirects, and strict JSON decoding
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status_code", [204, 400, 403, 404, 410, 422, 501])
def test_does_not_retry_non_retryable_statuses(status_code: int) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code)

    client, clock = _make_client(handler)
    with client, pytest.raises(SECHTTPError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 1
    assert exc_info.value.status_code == status_code
    assert exc_info.value.attempt == 1
    assert clock.sleeps == []


@pytest.mark.parametrize("status_code", [301, 302, 307, 308])
def test_rejects_unexpected_redirects_without_following_or_retrying(status_code: int) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, headers={"Location": "https://www.sec.gov/other.json"})

    client, clock = _make_client(handler)
    with client, pytest.raises(SECRedirectError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 1
    assert exc_info.value.status_code == status_code
    assert exc_info.value.location == "https://www.sec.gov/other.json"
    assert clock.sleeps == []


@pytest.mark.parametrize(
    "bad_body",
    [
        b"",
        b"{not valid json",
        b"\xff\xfe\xfd",
        b'{"value": NaN}',
        b'{"value": Infinity}',
        b'{"value": -Infinity}',
        b'{"value": 1e400}',
        b'{"value": -1e400}',
        b'{"value": 1e309}',
        b'{"revenue": 100, "revenue": 500}',
        b'{"outer": {"inner": 1, "inner": 2}}',
        b'{"items": [{"k": 1}, {"a": 1, "a": 2}]}',
    ],
)
def test_rejects_malformed_json_duplicates_overflow_and_constants(bad_body: bytes) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(200, content=bad_body)

    client, clock = _make_client(handler)
    with client, pytest.raises(SECMalformedResponseError) as exc_info:
        client.get_json("https://data.sec.gov/test.json")

    assert attempts == 1
    assert exc_info.value.status_code == 200
    assert clock.sleeps == []


def test_response_size_limit_allows_exact_boundary_and_rejects_excess() -> None:
    exact_payload = b'{"v":"12345"}'
    limit = len(exact_payload)

    def exact_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=exact_payload)

    client, _ = _make_client(exact_handler, max_response_bytes=limit)
    with client:
        resp = client.get_json("https://data.sec.gov/exact.json")
    assert resp.content == exact_payload
    assert resp.sha256 == hashlib.sha256(exact_payload).hexdigest()

    oversized_payload = b'{"v":"123456"}'
    attempts = 0

    def oversized_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(200, content=oversized_payload)

    oversized_client, clock = _make_client(oversized_handler, max_response_bytes=limit)
    with oversized_client, pytest.raises(SECResponseTooLargeError) as exc_info:
        oversized_client.get_json("https://data.sec.gov/too-big.json")

    assert attempts == 1
    assert clock.sleeps == []
    assert exc_info.value.status_code == 200
    assert exc_info.value.max_bytes == limit
    assert exc_info.value.received_bytes == len(oversized_payload)


def test_oversized_content_length_rejects_without_reading_body_chunks() -> None:
    read_called = False

    class CountingStream(httpx.SyncByteStream):
        def __iter__(self):
            nonlocal read_called
            read_called = True
            yield b'{"ok": true}'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Length": "100"},
            stream=CountingStream(),
        )

    client, _ = _make_client(handler, max_response_bytes=50)
    with client, pytest.raises(SECResponseTooLargeError) as exc_info:
        client.get_json("https://data.sec.gov/large.json")

    assert read_called is False
    assert exc_info.value.received_bytes == 100


def test_oversized_gzip_decoded_body_rejected_despite_small_compressed_wire_size() -> None:
    uncompressed = b'{"data":"' + (b"A" * 500) + b'"}'
    compressed = gzip.compress(uncompressed)
    assert len(compressed) < 100 < len(uncompressed)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=compressed,
            headers={
                "Content-Encoding": "gzip",
                "Content-Length": str(len(compressed)),
            },
        )

    client, _ = _make_client(handler, max_response_bytes=100)
    with client, pytest.raises(SECResponseTooLargeError) as exc_info:
        client.get_json("https://data.sec.gov/gzip-bomb.json")

    assert exc_info.value.max_bytes == 100


@pytest.mark.parametrize(
    ("scenario", "expected_exc"),
    [
        ("ok", None),
        ("too_large", SECResponseTooLargeError),
        ("malformed", SECMalformedResponseError),
        ("redirect", SECRedirectError),
        ("http_error", SECHTTPError),
        ("stream_timeout", SECTransportError),
    ],
)
def test_responses_are_closed_on_all_execution_paths(
    scenario: str,
    expected_exc: type[Exception] | None,
) -> None:
    closed_count = 0
    stream_count = 0

    class TrackingStream(httpx.SyncByteStream):
        def __init__(self, payload: bytes, *, raise_timeout: bool = False) -> None:
            self._payload = payload
            self._raise_timeout = raise_timeout

        def __iter__(self):
            if self._raise_timeout:
                raise httpx.ReadTimeout("stream stalled")
            yield self._payload

        def close(self) -> None:
            nonlocal closed_count
            closed_count += 1

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal stream_count
        stream_count += 1
        if scenario == "ok":
            return httpx.Response(200, stream=TrackingStream(b'{"ok":true}'))
        if scenario == "too_large":
            return httpx.Response(200, stream=TrackingStream(b'{"payload":"0123456789abcdef"}'))
        if scenario == "malformed":
            return httpx.Response(200, stream=TrackingStream(b"{bad"))
        if scenario == "redirect":
            return httpx.Response(
                302,
                headers={"Location": "https://www.sec.gov/other.json"},
                stream=TrackingStream(b""),
            )
        if scenario == "http_error":
            return httpx.Response(404, stream=TrackingStream(b"not found"))
        return httpx.Response(200, stream=TrackingStream(b"", raise_timeout=True))

    client, _ = _make_client(handler, max_response_bytes=20)
    with client:
        if expected_exc is None:
            resp = client.get_json("https://data.sec.gov/test.json")
            assert resp.data == {"ok": True}
        else:
            with pytest.raises(expected_exc):
                client.get_json("https://data.sec.gov/test.json")

    assert stream_count >= 1
    assert closed_count == stream_count


def test_approved_hosts_constant_contains_expected_sec_hosts() -> None:
    assert frozenset({"data.sec.gov", "www.sec.gov"}) == APPROVED_SEC_HOSTS
