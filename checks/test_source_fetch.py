from __future__ import annotations

import io
import subprocess
from pathlib import Path

import pytest

from ontario_civil_procedure import _source_fetch


class _CurlScript:
    def __init__(
        self,
        responses: list[tuple[int, int, tuple[tuple[str, str], ...], bytes]],
    ) -> None:
        self.responses = responses
        self.calls: list[tuple[tuple[str, ...], dict[str, str]]] = []
        self.processes: list[_FakeProcess] = []

    def __call__(
        self,
        command: tuple[str, ...],
        *,
        stdout: int,
        stderr: int,
        env: dict[str, str],
    ) -> _FakeProcess:
        assert stdout == subprocess.PIPE
        assert stderr == subprocess.PIPE
        self.calls.append((command, env))
        returncode, status, headers, body = self.responses.pop(0)
        header_output = Path(command[command.index("--dump-header") + 1])
        header_output.write_bytes(
            (
                f"HTTP/2 {status} response\r\n"
                + "".join(f"{name}: {value}\r\n" for name, value in headers)
                + "\r\n"
            ).encode("latin-1")
        )
        process = _FakeProcess(
            body,
            returncode=returncode,
            stderr=b"transient failure" if returncode else b"",
        )
        self.processes.append(process)
        return process


class _FakeProcess:
    def __init__(self, body: bytes, *, returncode: int, stderr: bytes) -> None:
        self.stdout: io.BytesIO = _TrackingBytesIO(body)
        self.stderr: io.BytesIO = io.BytesIO(stderr)
        self.returncode: int | None = returncode

    def wait(self, timeout: float | None = None) -> int:
        assert timeout is None or timeout > 0
        assert self.returncode is not None
        return self.returncode

    def poll(self) -> int | None:
        return self.returncode

    def kill(self) -> None:
        self.returncode = -9


class _TrackingBytesIO(io.BytesIO):
    def __init__(self, value: bytes) -> None:
        super().__init__(value)
        self.max_requested = 0

    def read(self, size: int | None = -1, /) -> bytes:
        self.max_requested = max(
            self.max_requested,
            -1 if size is None else size,
        )
        return super().read(size)


class _BrokenBytesIO(io.BytesIO):
    def read(self, size: int | None = -1, /) -> bytes:
        raise OSError("stream read failed")


def _policy(
    *,
    max_redirects: int = 2,
    max_attempts: int = 1,
    max_response_bytes: int = 1_000,
    accepted_content_types: frozenset[str] | None = None,
) -> _source_fetch.SourceFetchPolicy:
    return _source_fetch.SourceFetchPolicy(
        allowed_hosts=frozenset({"official.example", "redirect.example"}),
        **(
            {}
            if accepted_content_types is None
            else {"accepted_content_types": accepted_content_types}
        ),
        max_redirects=max_redirects,
        max_attempts=max_attempts,
        max_response_bytes=max_response_bytes,
        retry_backoff_seconds=0,
    )


def _budget(
    *,
    max_requests: int = 8,
    max_bytes: int = 8_000,
) -> _source_fetch.SourceFetchBudget:
    return _source_fetch.SourceFetchBudget(
        max_requests=max_requests,
        max_bytes=max_bytes,
        timeout_seconds=30,
    )


def _install(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[tuple[int, int, tuple[tuple[str, str], ...], bytes]],
) -> _CurlScript:
    script = _CurlScript(responses)
    monkeypatch.setattr(
        "ontario_civil_procedure._source_fetch.subprocess.Popen",
        script,
    )
    return script


def test_source_snapshot_records_redirects_and_strict_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [
            (0, 302, (("Location", "https://redirect.example/final"),), b"move"),
            (
                0,
                200,
                (("Content-Type", "text/html; charset=utf-8"),),
                b"<main>review canary</main>",
            ),
        ],
    )

    snapshot = _source_fetch.fetch_https_source(
        "https://official.example/start#fragment",
        policy=_policy(),
        budget=_budget(),
    )

    assert snapshot.requested_url == "https://official.example/start"
    assert snapshot.redirect_urls == ("https://redirect.example/final",)
    assert snapshot.final_url == "https://redirect.example/final"
    assert snapshot.text == "<main>review canary</main>"
    assert snapshot.raw_byte_length == 26
    assert snapshot.provenance_value() == {
        "requested_url": "https://official.example/start",
        "redirect_urls": ["https://redirect.example/final"],
        "final_url": "https://redirect.example/final",
        "raw_sha256": snapshot.raw_sha256,
        "raw_byte_length": 26,
        "content_type": "text/html",
        "text_sha256": snapshot.text_sha256,
    }
    assert "review canary" not in repr(snapshot.provenance_value())
    assert [call[0][-1] for call in script.calls] == [
        "https://official.example/start",
        "https://redirect.example/final",
    ]


def test_binary_source_snapshot_accepts_non_utf8_official_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = b"PK\x03\x04\xff"
    _install(
        monkeypatch,
        [
            (
                0,
                200,
                (("Content-Type", "application/vnd.example.document"),),
                content,
            )
        ],
    )
    policy = _policy(
        accepted_content_types=frozenset(("application/vnd.example.document",))
    )

    snapshot = _source_fetch.fetch_https_bytes(
        "https://official.example/document",
        policy=policy,
        budget=_budget(),
    )

    assert snapshot.body == content
    assert snapshot.raw_byte_length == len(content)
    assert snapshot.content_type == "application/vnd.example.document"


@pytest.mark.parametrize(
    "location",
    (
        "http://official.example/insecure",
        "https://unapproved.example/page",
        "https://official.example:444/page",
        "https://user:secret@official.example/page",
    ),
)
def test_source_fetch_refuses_unsafe_redirect_before_request(
    monkeypatch: pytest.MonkeyPatch,
    location: str,
) -> None:
    script = _install(
        monkeypatch,
        [(0, 302, (("Location", location),), b"move")],
    )

    with pytest.raises(ValueError):
        _source_fetch.fetch_https_source(
            "https://official.example/start",
            policy=_policy(),
            budget=_budget(),
        )

    assert len(script.calls) == 1


def test_source_fetch_caps_redirects_and_requires_one_location(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install(
        monkeypatch,
        [
            (
                0,
                302,
                (
                    ("Location", "https://official.example/a"),
                    ("Location", "https://official.example/b"),
                ),
                b"",
            )
        ],
    )
    with pytest.raises(RuntimeError, match="requires one Location"):
        _source_fetch.fetch_https_source(
            "https://official.example/start",
            policy=_policy(),
            budget=_budget(),
        )


def test_source_fetch_stops_at_the_redirect_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [
            (
                0,
                302,
                (("Location", "https://official.example/one"),),
                b"",
            ),
            (
                0,
                302,
                (("Location", "https://official.example/two"),),
                b"",
            ),
        ],
    )

    with pytest.raises(RuntimeError, match="redirect limit"):
        _source_fetch.fetch_https_source(
            "https://official.example/start",
            policy=_policy(max_redirects=1),
            budget=_budget(),
        )
    assert len(script.calls) == 2


def test_source_fetch_retries_transient_transport_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [
            (28, 0, (), b"partial"),
            (0, 200, (("Content-Type", "text/html"),), b"complete"),
        ],
    )

    snapshot = _source_fetch.fetch_https_source(
        "https://official.example/start",
        policy=_policy(max_attempts=2),
        budget=_budget(),
    )

    assert snapshot.text == "complete"
    assert len(script.calls) == 2


def test_source_fetch_enforces_family_request_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [
            (0, 200, (("Content-Type", "text/html"),), b"one"),
        ],
    )
    budget = _budget(max_requests=1)
    policy = _policy()

    assert (
        _source_fetch.fetch_https_source(
            "https://official.example/one",
            policy=policy,
            budget=budget,
        ).text
        == "one"
    )
    with pytest.raises(RuntimeError, match="request budget"):
        _source_fetch.fetch_https_source(
            "https://official.example/two",
            policy=policy,
            budget=budget,
        )
    assert len(script.calls) == 1


def test_source_fetch_enforces_response_and_family_byte_budgets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [(0, 200, (("Content-Type", "text/html"),), b"too-large")],
    )

    with pytest.raises(RuntimeError, match="byte"):
        _source_fetch.fetch_https_source(
            "https://official.example/start",
            policy=_policy(max_response_bytes=3),
            budget=_budget(max_bytes=3),
        )
    assert script.processes[0].stdout.max_requested == 4


def test_source_fetch_enforces_elapsed_family_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticks = iter((10.0, 12.0))
    monkeypatch.setattr(
        "ontario_civil_procedure._source_fetch.time.monotonic",
        lambda: next(ticks),
    )
    script = _install(
        monkeypatch,
        [(0, 200, (("Content-Type", "text/html"),), b"unused")],
    )
    budget = _source_fetch.SourceFetchBudget(
        max_requests=1,
        max_bytes=100,
        timeout_seconds=1,
    )

    with pytest.raises(RuntimeError, match="time budget"):
        _source_fetch.fetch_https_source(
            "https://official.example/start",
            policy=_policy(),
            budget=budget,
        )
    assert not script.calls


def test_source_fetch_reaps_process_and_releases_budget_on_stream_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broken = _FakeProcess(b"", returncode=0, stderr=b"")
    broken.stdout = _BrokenBytesIO()
    broken.returncode = None
    fallback = _CurlScript(
        [(0, 200, (("Content-Type", "text/html"),), b"ok")]
    )
    launches = 0

    def launch(
        command: tuple[str, ...],
        *,
        stdout: int,
        stderr: int,
        env: dict[str, str],
    ) -> _FakeProcess:
        nonlocal launches
        launches += 1
        if launches == 1:
            return broken
        return fallback(command, stdout=stdout, stderr=stderr, env=env)

    monkeypatch.setattr(
        "ontario_civil_procedure._source_fetch.subprocess.Popen",
        launch,
    )
    budget = _budget(max_requests=2, max_bytes=3)
    policy = _policy(max_response_bytes=3)

    with pytest.raises(RuntimeError, match="could not read official source response"):
        _source_fetch.fetch_https_source(
            "https://official.example/broken",
            policy=policy,
            budget=budget,
        )
    assert broken.returncode == -9
    assert broken.stdout.closed
    assert (
        _source_fetch.fetch_https_source(
            "https://official.example/retry",
            policy=policy,
            budget=budget,
        ).text
        == "ok"
    )


@pytest.mark.parametrize(
    ("headers", "body", "message"),
    (
        ((("Content-Type", "application/pdf"),), b"%PDF", "content type"),
        ((("Content-Type", "text/html"),), b"\xff", "valid UTF-8"),
        ((), b"text", "one Content-Type"),
    ),
)
def test_source_fetch_refuses_unusable_content(
    monkeypatch: pytest.MonkeyPatch,
    headers: tuple[tuple[str, str], ...],
    body: bytes,
    message: str,
) -> None:
    _install(monkeypatch, [(0, 200, headers, body)])

    with pytest.raises(RuntimeError, match=message):
        _source_fetch.fetch_https_source(
            "https://official.example/start",
            policy=_policy(),
            budget=_budget(),
        )


def test_source_fetch_accepts_an_explicit_legacy_text_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install(
        monkeypatch,
        [(0, 200, (("Content-Type", "text/html"),), b"caf\xe9")],
    )
    policy = _source_fetch.SourceFetchPolicy(
        allowed_hosts=frozenset({"official.example"}),
        fallback_text_encoding="windows-1252",
        max_attempts=1,
    )

    snapshot = _source_fetch.fetch_https_source(
        "https://official.example/legacy",
        policy=policy,
        budget=_budget(),
    )

    assert snapshot.text == "café"


def test_source_fetch_disables_inherited_curl_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [(0, 200, (("Content-Type", "text/html"),), b"ok")],
    )
    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.example")
    monkeypatch.setenv("CURL_CA_BUNDLE", "/untrusted/ca.pem")
    monkeypatch.setenv("PYTHONPATH", "/untrusted/python")

    _source_fetch.fetch_https_source(
        "https://official.example/start",
        policy=_policy(),
        budget=_budget(),
    )

    command, environment = script.calls[0]
    assert command[:2] == ("curl", "--disable")
    assert command[command.index("--noproxy") + 1] == "*"
    assert command[command.index("--user-agent") + 1] == (
        "on-civil-procedure-source-review/1"
    )
    assert {
        "HTTPS_PROXY",
        "CURL_CA_BUNDLE",
        "PYTHONPATH",
    }.isdisjoint(environment)


def test_same_host_text_wrapper_keeps_legacy_call_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [(0, 200, (("Content-Type", "text/plain"),), b"current")],
    )

    assert (
        _source_fetch.fetch_https_text(
            "https://official.example/current",
            timeout_seconds=5,
        )
        == "current"
    )
    assert len(script.calls) == 1


def test_text_wrapper_rejects_an_explicit_empty_host_set() -> None:
    with pytest.raises(ValueError, match="host is not allowed"):
        _source_fetch.fetch_https_text(
            "https://official.example/current",
            allowed_hosts=frozenset(),
        )


@pytest.mark.parametrize("value", (float("nan"), float("inf")))
def test_source_fetch_rejects_non_finite_time_limits(value: float) -> None:
    with pytest.raises(ValueError, match="timeouts must be positive"):
        _source_fetch.SourceFetchPolicy(
            allowed_hosts=frozenset({"official.example"}),
            response_timeout_seconds=value,
        )
    with pytest.raises(ValueError, match="limits must be positive"):
        _source_fetch.SourceFetchBudget(
            max_requests=1,
            max_bytes=1,
            timeout_seconds=value,
        )


def test_source_snapshot_provenance_is_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = b"stable response"
    _install(
        monkeypatch,
        [
            (0, 200, (("Content-Type", "text/html"),), body),
            (0, 200, (("Content-Type", "text/html"),), body),
        ],
    )
    policy = _policy()

    first = _source_fetch.fetch_https_source(
        "https://official.example/stable",
        policy=policy,
        budget=_budget(),
    )
    second = _source_fetch.fetch_https_source(
        "https://official.example/stable",
        policy=policy,
        budget=_budget(),
    )

    assert first.provenance_value() == second.provenance_value()


def test_text_wrapper_accepts_an_explicit_official_redirect_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = _install(
        monkeypatch,
        [
            (
                0,
                302,
                (("Location", "https://redirect.example/current"),),
                b"move",
            ),
            (0, 200, (("Content-Type", "text/plain"),), b"current"),
        ],
    )

    assert (
        _source_fetch.fetch_https_text(
            "https://official.example/current",
            timeout_seconds=5,
            allowed_hosts=frozenset(
                {"official.example", "redirect.example"}
            ),
        )
        == "current"
    )
    assert len(script.calls) == 2
