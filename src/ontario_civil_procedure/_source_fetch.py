"""Bounded HTTPS snapshots for official-source update workflows."""

from __future__ import annotations

import codecs
import hashlib
import math
import os
import subprocess
import tempfile
import threading
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_RETRYABLE_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
_RETRYABLE_CURL_CODES = frozenset({5, 6, 7, 18, 28, 35, 47, 52, 55, 56, 92})
_DEFAULT_CONTENT_TYPES = frozenset(
    {
        "application/xhtml+xml",
        "text/html",
        "text/plain",
    }
)
_USER_AGENT = "on-civil-procedure-source-review/1"
_MAX_HEADER_BYTES = 131_072


@dataclass(frozen=True, slots=True)
class SourceFetchPolicy:
    """Finite network policy for one official-source family."""

    allowed_hosts: frozenset[str]
    accepted_content_types: frozenset[str] = _DEFAULT_CONTENT_TYPES
    user_agent: str = _USER_AGENT
    connect_timeout_seconds: float = 10.0
    response_timeout_seconds: float = 30.0
    max_response_bytes: int = 8_000_000
    max_redirects: int = 4
    max_attempts: int = 3
    retry_backoff_seconds: float = 0.25
    fallback_text_encoding: str | None = None

    def __post_init__(self) -> None:
        hosts = frozenset(_canonical_host(host) for host in self.allowed_hosts)
        content_types = frozenset(
            value.strip().casefold() for value in self.accepted_content_types
        )
        if not hosts:
            raise ValueError("source fetch policy requires at least one host")
        if not content_types or "" in content_types:
            raise ValueError("source fetch policy requires content types")
        if (
            not self.user_agent
            or self.user_agent != self.user_agent.strip()
            or len(self.user_agent) > 200
            or any(
                ord(character) < 32 or ord(character) == 127
                for character in self.user_agent
            )
        ):
            raise ValueError("source fetch user agent is invalid")
        if not _positive_finite(
            self.connect_timeout_seconds
        ) or not _positive_finite(self.response_timeout_seconds):
            raise ValueError("source fetch timeouts must be positive")
        if self.max_response_bytes <= 0:
            raise ValueError("source fetch byte limit must be positive")
        if self.max_redirects < 0 or self.max_attempts <= 0:
            raise ValueError("source fetch retry and redirect limits are invalid")
        if not math.isfinite(self.retry_backoff_seconds) or (
            self.retry_backoff_seconds < 0
        ):
            raise ValueError("source fetch retry backoff cannot be negative")
        fallback_encoding = self.fallback_text_encoding
        if fallback_encoding is not None:
            try:
                fallback_encoding = codecs.lookup(fallback_encoding).name
            except LookupError as error:
                raise ValueError("source fetch fallback encoding is invalid") from error
        object.__setattr__(self, "allowed_hosts", hosts)
        object.__setattr__(self, "accepted_content_types", content_types)
        object.__setattr__(self, "fallback_text_encoding", fallback_encoding)


@dataclass(frozen=True, slots=True)
class SourceSnapshot:
    """One decoded response plus provenance safe to retain in a proposal."""

    requested_url: str
    redirect_urls: tuple[str, ...]
    final_url: str
    raw_sha256: str
    raw_byte_length: int
    content_type: str
    text_sha256: str
    text: str

    def provenance_value(self) -> dict[str, object]:
        """Return strict provenance without serializing the fetched body."""

        return {
            "requested_url": self.requested_url,
            "redirect_urls": list(self.redirect_urls),
            "final_url": self.final_url,
            "raw_sha256": self.raw_sha256,
            "raw_byte_length": self.raw_byte_length,
            "content_type": self.content_type,
            "text_sha256": self.text_sha256,
        }


@dataclass(frozen=True, slots=True)
class BinarySourceSnapshot:
    """One bounded binary response plus its retained provenance."""

    requested_url: str
    redirect_urls: tuple[str, ...]
    final_url: str
    raw_sha256: str
    raw_byte_length: int
    content_type: str
    body: bytes = field(repr=False)


class SourceFetchBudget:
    """Thread-safe whole-family request, byte, and wall-clock budget."""

    def __init__(
        self,
        *,
        max_requests: int,
        max_bytes: int,
        timeout_seconds: float,
    ) -> None:
        if (
            max_requests <= 0
            or max_bytes <= 0
            or not _positive_finite(timeout_seconds)
        ):
            raise ValueError("source fetch budget limits must be positive")
        self._max_requests = max_requests
        self._max_bytes = max_bytes
        self._deadline = time.monotonic() + timeout_seconds
        self._requests = 0
        self._used_bytes = 0
        self._reserved_bytes = 0
        self._lock = threading.Lock()

    def remaining_seconds(self) -> float:
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("official source family exceeded its time budget")
        return remaining

    def reserve(self, requested_bytes: int) -> _BudgetReservation:
        with self._lock:
            if self._deadline - time.monotonic() <= 0:
                raise RuntimeError("official source family exceeded its time budget")
            if self._requests >= self._max_requests:
                raise RuntimeError("official source family exceeded its request budget")
            available = self._max_bytes - self._used_bytes - self._reserved_bytes
            if available <= 0:
                raise RuntimeError("official source family exceeded its byte budget")
            allowance = min(requested_bytes, available)
            self._requests += 1
            self._reserved_bytes += allowance
            return _BudgetReservation(self, allowance)

    def _finish(self, allowance: int, used_bytes: int) -> None:
        with self._lock:
            self._reserved_bytes -= allowance
            self._used_bytes += used_bytes
            if self._used_bytes > self._max_bytes:
                raise RuntimeError("official source family exceeded its byte budget")


class _BudgetReservation:
    def __init__(self, budget: SourceFetchBudget, allowance: int) -> None:
        self.budget = budget
        self.allowance = allowance
        self._finished = False

    def finish(self, used_bytes: int) -> None:
        if self._finished:
            raise RuntimeError("source fetch reservation was already finished")
        self._finished = True
        self.budget._finish(self.allowance, used_bytes)

    @property
    def finished(self) -> bool:
        return self._finished


@dataclass(frozen=True, slots=True)
class _CurlResponse:
    status: int
    headers: dict[str, tuple[str, ...]]
    body: bytes


def fetch_https_source(
    url: str,
    *,
    policy: SourceFetchPolicy,
    budget: SourceFetchBudget,
) -> SourceSnapshot:
    """Fetch and decode one official source after bounded binary retrieval."""

    raw = fetch_https_bytes(url, policy=policy, budget=budget)
    try:
        text = raw.body.decode("utf-8")
    except UnicodeDecodeError as error:
        if policy.fallback_text_encoding is None:
            raise RuntimeError(
                f"official source was not valid UTF-8: {raw.final_url}"
            ) from error
        text = raw.body.decode(policy.fallback_text_encoding)
    return SourceSnapshot(
        requested_url=raw.requested_url,
        redirect_urls=raw.redirect_urls,
        final_url=raw.final_url,
        raw_sha256=raw.raw_sha256,
        raw_byte_length=raw.raw_byte_length,
        content_type=raw.content_type,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text=text,
    )


def fetch_https_bytes(
    url: str,
    *,
    policy: SourceFetchPolicy,
    budget: SourceFetchBudget,
) -> BinarySourceSnapshot:
    """Fetch one official source while enforcing every hop and family bound."""

    requested_url = _validate_url(url, policy.allowed_hosts)
    current_url = requested_url
    redirect_urls: list[str] = []
    for redirect_count in range(policy.max_redirects + 1):
        response = _fetch_with_retries(
            current_url,
            policy=policy,
            budget=budget,
        )
        if response.status in _REDIRECT_STATUSES:
            locations = response.headers.get("location", ())
            if len(locations) != 1 or not locations[0].strip():
                raise RuntimeError(
                    f"official source redirect requires one Location: {current_url}"
                )
            if redirect_count >= policy.max_redirects:
                raise RuntimeError(
                    f"official source exceeded its redirect limit: {requested_url}"
                )
            target = _validate_url(
                urljoin(current_url, locations[0].strip()),
                policy.allowed_hosts,
            )
            redirect_urls.append(target)
            current_url = target
            continue
        if not 200 <= response.status < 300:
            raise RuntimeError(
                f"official source returned HTTP {response.status}: {current_url}"
            )
        content_type = _content_type(response.headers, current_url)
        if content_type not in policy.accepted_content_types:
            raise RuntimeError(
                f"official source returned unsupported content type "
                f"{content_type!r}: {current_url}"
            )
        return BinarySourceSnapshot(
            requested_url=requested_url,
            redirect_urls=tuple(redirect_urls),
            final_url=current_url,
            raw_sha256=hashlib.sha256(response.body).hexdigest(),
            raw_byte_length=len(response.body),
            content_type=content_type,
            body=response.body,
        )
    raise AssertionError("redirect loop exceeded its explicit bound")


def fetch_https_text(
    url: str,
    *,
    timeout_seconds: int = 30,
    allowed_hosts: frozenset[str] | None = None,
) -> str:
    """Compatibility wrapper for one explicitly host-bounded text fetch."""

    hosts = (
        frozenset({_host_from_url(url)})
        if allowed_hosts is None
        else allowed_hosts
    )
    validated = _validate_url(url, hosts)
    policy = SourceFetchPolicy(
        allowed_hosts=hosts,
        response_timeout_seconds=float(timeout_seconds),
    )
    request_bound = policy.max_attempts * (policy.max_redirects + 1)
    budget = SourceFetchBudget(
        max_requests=request_bound,
        max_bytes=policy.max_response_bytes * request_bound,
        timeout_seconds=float(timeout_seconds),
    )
    return fetch_https_source(validated, policy=policy, budget=budget).text


def _fetch_with_retries(
    url: str,
    *,
    policy: SourceFetchPolicy,
    budget: SourceFetchBudget,
) -> _CurlResponse:
    last_error: RuntimeError | None = None
    for attempt in range(policy.max_attempts):
        try:
            response = _curl_once(url, policy=policy, budget=budget)
        except _RetryableFetchError as error:
            last_error = RuntimeError(str(error))
        else:
            if response.status not in _RETRYABLE_STATUSES:
                return response
            last_error = RuntimeError(
                f"official source returned HTTP {response.status}: {url}"
            )
        if attempt + 1 == policy.max_attempts:
            assert last_error is not None
            raise last_error
        delay = policy.retry_backoff_seconds * (2**attempt)
        if delay:
            if delay >= budget.remaining_seconds():
                raise RuntimeError(
                    "official source family exceeded its time budget"
                ) from last_error
            time.sleep(delay)
    raise AssertionError("retry loop exceeded its explicit bound")


class _RetryableFetchError(RuntimeError):
    pass


def _curl_once(
    url: str,
    *,
    policy: SourceFetchPolicy,
    budget: SourceFetchBudget,
) -> _CurlResponse:
    reservation = budget.reserve(policy.max_response_bytes)
    body = bytearray()
    try:
        with tempfile.TemporaryDirectory(
            prefix="ontario-source-fetch-"
        ) as temporary:
            root = Path(temporary)
            headers_path = root / "headers"
            timeout = min(
                policy.response_timeout_seconds,
                budget.remaining_seconds(),
            )
            command = (
                "curl",
                "--disable",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--max-redirs",
                "0",
                "--noproxy",
                "*",
                "--user-agent",
                policy.user_agent,
                "--connect-timeout",
                _seconds(policy.connect_timeout_seconds),
                "--max-time",
                _seconds(timeout),
                "--silent",
                "--show-error",
                "--dump-header",
                str(headers_path),
                url,
            )
            try:
                process = subprocess.Popen(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=_curl_environment(root),
                )
            except OSError as error:
                raise RuntimeError(
                    f"could not start official source fetch: {error}"
                ) from error
            try:
                return _read_curl_response(
                    process,
                    headers_path=headers_path,
                    url=url,
                    timeout=timeout,
                    budget=budget,
                    reservation=reservation,
                    body=body,
                )
            finally:
                _stop_process(process)
                assert process.stdout is not None
                assert process.stderr is not None
                with suppress(OSError):
                    process.stdout.close()
                with suppress(OSError):
                    process.stderr.close()
    finally:
        if not reservation.finished:
            reservation.finish(min(len(body), reservation.allowance))


def _read_curl_response(
    process: subprocess.Popen[bytes],
    *,
    headers_path: Path,
    url: str,
    timeout: float,
    budget: SourceFetchBudget,
    reservation: _BudgetReservation,
    body: bytearray,
) -> _CurlResponse:
    assert process.stdout is not None
    assert process.stderr is not None
    try:
        while len(body) <= reservation.allowance:
            remaining = reservation.allowance + 1 - len(body)
            chunk = process.stdout.read(min(65_536, remaining))
            if not chunk:
                break
            body.extend(chunk)
    except OSError as error:
        raise RuntimeError(
            f"could not read official source response: {url}"
        ) from error
    if len(body) > reservation.allowance:
        raise RuntimeError(f"official source exceeded its byte limit: {url}")
    try:
        process.wait(timeout=min(timeout, budget.remaining_seconds()))
    except (subprocess.TimeoutExpired, RuntimeError) as error:
        raise _RetryableFetchError(f"timed out fetching {url}") from error
    try:
        stderr = process.stderr.read(_MAX_HEADER_BYTES + 1)
    except OSError as error:
        raise RuntimeError(
            f"could not read official source error output: {url}"
        ) from error
    if len(stderr) > _MAX_HEADER_BYTES:
        raise RuntimeError("official source error output exceeded its limit")
    if process.returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip()
        message = f"could not fetch official source: {detail[:500]}"
        if process.returncode in _RETRYABLE_CURL_CODES:
            raise _RetryableFetchError(message)
        raise RuntimeError(message)
    if _file_size(headers_path) > _MAX_HEADER_BYTES:
        raise RuntimeError("official source response headers exceeded their limit")
    try:
        raw_headers = headers_path.read_bytes()
    except OSError as error:
        raise RuntimeError(
            "official source response headers could not be read"
        ) from error
    status, headers = _parse_headers(raw_headers)
    return _CurlResponse(status=status, headers=headers, body=bytes(body))


def _parse_headers(raw: bytes) -> tuple[int, dict[str, tuple[str, ...]]]:
    normalized = raw.replace(b"\r\n", b"\n")
    blocks = tuple(
        block
        for block in normalized.split(b"\n\n")
        if block.strip().startswith(b"HTTP/")
    )
    if not blocks:
        raise RuntimeError("official source response headers were missing")
    status_line = blocks[-1].splitlines()[0].split()
    if len(status_line) < 2:
        raise RuntimeError("official source response status was invalid")
    try:
        status = int(status_line[1])
    except ValueError as error:
        raise RuntimeError("official source response status was invalid") from error
    values: dict[str, list[str]] = {}
    for line in blocks[-1].splitlines()[1:]:
        if not line:
            continue
        if line[:1] in {b" ", b"\t"} or b":" not in line:
            raise RuntimeError("official source response headers were invalid")
        name, value = line.split(b":", 1)
        try:
            key = name.decode("ascii").strip().casefold()
            decoded = value.decode("latin-1").strip()
        except UnicodeDecodeError as error:
            raise RuntimeError("official source response headers were invalid") from error
        if not key:
            raise RuntimeError("official source response headers were invalid")
        values.setdefault(key, []).append(decoded)
    return status, {key: tuple(items) for key, items in values.items()}


def _content_type(headers: dict[str, tuple[str, ...]], url: str) -> str:
    values = headers.get("content-type", ())
    if len(values) != 1:
        raise RuntimeError(
            f"official source response requires one Content-Type: {url}"
        )
    return values[0].split(";", 1)[0].strip().casefold()


def _validate_url(url: str, allowed_hosts: frozenset[str]) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme.casefold() != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.hostname is None
        or parsed.port not in {None, 443}
    ):
        raise ValueError("official source fetches require default-port HTTPS URLs")
    host = _canonical_host(parsed.hostname)
    if host not in allowed_hosts:
        raise ValueError(f"official source host is not allowed: {host}")
    path = "/" if not parsed.path else parsed.path
    return urlunsplit(("https", parsed.netloc, path, parsed.query, ""))


def _host_from_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.hostname is None:
        raise ValueError("official source URL requires a host")
    return _canonical_host(parsed.hostname)


def _canonical_host(host: str) -> str:
    value = host.strip().rstrip(".").casefold()
    if not value or "/" in value or ":" in value:
        raise ValueError("official source host is invalid")
    try:
        return value.encode("idna").decode("ascii")
    except UnicodeError as error:
        raise ValueError("official source host is invalid") from error


def _curl_environment(temporary: Path) -> dict[str, str]:
    environment = {
        "CURL_HOME": str(temporary),
        "HOME": str(temporary),
        "LANG": "C",
        "LC_ALL": "C",
        "NO_PROXY": "*",
    }
    for name in ("PATH", "PATHEXT", "SYSTEMROOT", "SystemRoot", "WINDIR"):
        value = os.environ.get(name)
        if value is not None:
            environment[name] = value
    return environment


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def _seconds(value: float) -> str:
    return f"{max(value, 0.001):.3f}"


def _positive_finite(value: float) -> bool:
    return math.isfinite(value) and value > 0


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.kill()
    with suppress(subprocess.TimeoutExpired):
        process.wait(timeout=1)
