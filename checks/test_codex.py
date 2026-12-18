from __future__ import annotations

import json
import os
import shutil
import signal
import sys
import time
from hashlib import sha256
from pathlib import Path
from textwrap import dedent

import pytest

from agent_checks import codex
from agent_checks.codex import AgentCheckError
from agent_checks.reporting import agent_report


def _fake_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, script: str) -> None:
    executable = tmp_path / "codex"
    executable.write_text(f"#!{sys.executable}\n" + dedent(script), encoding="utf-8")
    executable.chmod(0o755)
    monkeypatch.setattr(codex.shutil, "which", lambda _: str(executable))


def test_run_captures_received_events_and_drains_both_pipes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    events = [
        {"type": "thread.started", "thread_id": "test"},
        {"type": "item.started", "item": {"id": "tool-1", "type": "web_search"}},
        {
            "type": "item.completed",
            "item": {"id": "tool-1", "type": "web_search", "query": "café"},
        },
        {
            "type": "turn.completed",
            "usage": {"input_tokens": 12, "cached_input_tokens": 0, "output_tokens": 3},
        },
    ]
    encoded = [json.dumps(event, ensure_ascii=False).encode() for event in events]
    stdout = b"startup noise\n" + b"\n".join(encoded[:2]) + b"\n[]\n"
    stdout += encoded[2] + b"\r\n" + encoded[3]
    _fake_cli(
        monkeypatch,
        tmp_path,
        f"""
        import os
        from pathlib import Path
        import sys
        import time
        first = {b"startup noise\n" + b"\n".join(encoded[:2]) + b"\n[]\n"!r}
        os.write(1, first)
        os.write(2, b'e' * 200000)
        time.sleep(0.2)
        second = {encoded[2]!r}
        split = second.index('é'.encode()) + 1
        os.write(1, second[:split])
        time.sleep(0.2)
        os.write(1, second[split:] + b'\\r\\n' + {encoded[3]!r})
        Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text('{{"ok": true}}')
        """,
    )

    run = codex.run_codex(
        prompt="Observe the local test.",
        response_schema={},
        model="test-model",
        reasoning="low",
        workdir=tmp_path,
        temporary=tmp_path / "run",
        timeout_seconds=5,
    )

    assert run.response == {"ok": True}
    assert run.event_log == tuple(events)
    assert run.tool_calls == ("web_search",)
    assert (tmp_path / "run/stdout.jsonl").read_bytes() == stdout
    assert (tmp_path / "run/stderr.log").read_bytes() == b"e" * 200000
    assert run.event_log_sha256 == sha256(stdout.replace(b"\r\n", b"\n")).hexdigest()
    assert [entry["event_index"] for entry in run.event_timing] == list(range(4))
    elapsed = [entry["elapsed_seconds"] for entry in run.event_timing]
    assert elapsed == sorted(elapsed)
    assert elapsed[2] - elapsed[1] >= 0.3
    assert 0 <= elapsed[0] <= elapsed[-1] <= run.elapsed_seconds + 0.01
    assert json.loads((tmp_path / "run/event-timing.json").read_text()) == list(
        run.event_timing
    )
    assert run.usage == {
        "input_tokens": 12,
        "cached_input_tokens": 0,
        "output_tokens": 3,
        "reasoning_output_tokens": None,
    }
    assert json.loads((tmp_path / "run/usage.json").read_text()) == run.usage

    report = agent_report(
        run,
        model="test-model",
        reasoning="low",
        score=1,
        score_maximum=1,
        failures=(),
    )
    shutil.rmtree(tmp_path / "run")
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report))
    saved = json.loads(report_path.read_text())
    call = saved["tool_metrics"]["calls"][0]
    assert call["tool"] == "web_search"
    assert call["elapsed_seconds"] >= 0.3
    assert call["response_bytes"] is None
    assert saved["usage"]["input_tokens"] == 12
    assert saved["tool_metrics"]["by_tool"]["web_search"]["calls"] == 1


def test_tool_counters_keep_failures_and_missing_measurements_explicit() -> None:
    result = {"text": "café"}
    events = (
        {
            "type": "item.started",
            "item": {
                "type": "mcp_tool_call",
                "id": "a",
                "server": "test",
                "tool": "find",
            },
        },
        {
            "type": "item.started",
            "item": {
                "type": "mcp_tool_call",
                "id": "b",
                "server": "test",
                "tool": "find",
            },
        },
        {
            "type": "item.completed",
            "item": {
                "type": "mcp_tool_call",
                "id": "a",
                "server": "test",
                "tool": "find",
                "status": "completed",
                "result": result,
            },
        },
        {
            "type": "item.completed",
            "item": {
                "type": "mcp_tool_call",
                "id": "b",
                "server": "test",
                "tool": "find",
                "status": "failed",
                "error": "unavailable",
            },
        },
        {
            "type": "item.completed",
            "item": {
                "type": "web_search",
                "id": "c",
            },
        },
        {
            "type": "item.started",
            "item": {
                "type": "web_search",
                "id": "d",
            },
        },
    )
    run = codex.AgentRun(
        response={},
        elapsed_seconds=6,
        event_log=events,
        event_timing=tuple(
            {"event_index": i, "elapsed_seconds": t}
            for i, t in enumerate((0.5, 1.0, 2.0, 3.0, 4.0, 5.0))
        ),
    )
    report = agent_report(
        run,
        model="test-model",
        reasoning="low",
        score=0,
        score_maximum=1,
        failures=("unavailable",),
    )
    metrics = report["tool_metrics"]
    assert metrics["calls"][0]["response_bytes"] == len(
        json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
    )
    tool = metrics["by_tool"]["test.find"]
    assert (tool["calls"], tool["failures"], tool["timed_calls"]) == (2, 1, 2)
    assert tool["summed_call_seconds"] == 3.5
    web = metrics["by_tool"]["web_search"]
    assert (web["calls"], web["incomplete"], web["timed_calls"]) == (2, 1, 0)
    assert web["summed_call_seconds"] is None
    assert web["response_bytes"] is None


@pytest.mark.parametrize("http", (False, True))
@pytest.mark.parametrize("chatgpt", (False, True))
def test_mcp_configuration_and_optional_chatgpt_login(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, http: bool, chatgpt: bool
) -> None:
    monkeypatch.setenv("CODEX_API_KEY", "test-only-codex-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-openai-key")
    monkeypatch.setenv("AGENT_CHECK_KEEP", "preserved")
    _fake_cli(
        monkeypatch,
        tmp_path,
        """
        import json
        import os
        from pathlib import Path
        import sys
        import tomllib
        configuration = {}
        for index, argument in enumerate(sys.argv):
            if argument == '--config':
                key, value = sys.argv[index + 1].split('=', 1)
                configuration[key] = tomllib.loads('value=' + value)['value']
        result = {
            'configuration': configuration,
            'api_key_present': any(key in os.environ for key in ('CODEX_API_KEY', 'OPENAI_API_KEY')),
            'kept': os.environ['AGENT_CHECK_KEEP'],
            'stdin_is_null': os.path.samestat(os.fstat(0), os.stat(os.devnull)),
        }
        Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text(json.dumps(result))
        """,
    )
    server = (
        codex.HttpMcpServer(
            "ontario",
            "http://127.0.0.1:9000/mcp",
            (("X-Run-ID", 'value with "quotes" and \\ slash'),),
        )
        if http
        else codex.StdioMcpServer("ontario", "python", ("-m", "fixture"))
    )

    run = codex.run_codex(
        prompt="Inspect configuration.",
        response_schema={},
        model="test-model",
        reasoning="medium",
        workdir=tmp_path,
        temporary=tmp_path / "run",
        timeout_seconds=5,
        mcp_server=server,
        login_method="chatgpt" if chatgpt else None,
    )

    config = run.response["configuration"]
    assert run.response["api_key_present"] is not chatgpt
    assert run.response["kept"] == "preserved"
    assert run.response["stdin_is_null"] is True
    assert config["mcp_servers.ontario.required"] is True
    assert os.environ["CODEX_API_KEY"] == "test-only-codex-key"
    assert os.environ["OPENAI_API_KEY"] == "test-only-openai-key"
    if chatgpt:
        assert config["forced_login_method"] == "chatgpt"
    else:
        assert "forced_login_method" not in config
    if http:
        assert config["mcp_servers.ontario.url"] == "http://127.0.0.1:9000/mcp"
        assert config["mcp_servers.ontario.http_headers"] == {
            "X-Run-ID": 'value with "quotes" and \\ slash'
        }
        assert "mcp_servers.ontario.command" not in config
    else:
        assert config["mcp_servers.ontario.command"] == "python"
        assert config["mcp_servers.ontario.args"] == ["-m", "fixture"]
        assert "mcp_servers.ontario.url" not in config


@pytest.mark.parametrize(
    ("final_usage", "expected"),
    (
        (
            {
                "input_tokens": 8,
                "cached_input_tokens": 2,
                "output_tokens": 4,
                "reasoning_output_tokens": 1,
            },
            {
                "input_tokens": 8,
                "cached_input_tokens": 2,
                "output_tokens": 4,
                "reasoning_output_tokens": 1,
            },
        ),
        (
            {"input_tokens": True, "cached_input_tokens": -1, "output_tokens": "4"},
            {
                "input_tokens": None,
                "cached_input_tokens": None,
                "output_tokens": None,
                "reasoning_output_tokens": None,
            },
        ),
        (
            None,
            {
                "input_tokens": None,
                "cached_input_tokens": None,
                "output_tokens": None,
                "reasoning_output_tokens": None,
            },
        ),
    ),
)
def test_usage_preserves_last_turn_counters_without_inventing_missing_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    final_usage: dict[str, object] | None,
    expected: dict[str, int | None],
) -> None:
    events = [
        {"type": "turn.completed", "usage": {"input_tokens": 100}},
        {"type": "turn.completed", "usage": final_usage},
    ]
    _fake_cli(
        monkeypatch,
        tmp_path,
        f"""
        import json
        from pathlib import Path
        import sys
        for event in {events!r}:
            print(json.dumps(event))
        Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text('{{}}')
        """,
    )
    run = codex.run_codex(
        prompt="Read usage.",
        response_schema={},
        model="test-model",
        reasoning="low",
        workdir=tmp_path,
        temporary=tmp_path / "run",
        timeout_seconds=5,
    )
    assert run.event_log == tuple(events)
    assert run.usage == expected


def test_failed_run_preserves_raw_logs_and_unavailable_usage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_cli(
        monkeypatch,
        tmp_path,
        """
        import sys
        print('{"type":"turn.failed","error":"fixture"}', flush=True)
        print('fixture stderr', file=sys.stderr, flush=True)
        sys.exit(7)
        """,
    )
    with pytest.raises(AgentCheckError, match="exited with code 7"):
        codex.run_codex(
            prompt="Fail locally.",
            response_schema={},
            model="test-model",
            reasoning="low",
            workdir=tmp_path,
            temporary=tmp_path / "run",
            timeout_seconds=5,
        )
    assert (
        json.loads((tmp_path / "run/stdout.jsonl").read_text())["type"] == "turn.failed"
    )
    assert (tmp_path / "run/stderr.log").read_text() == "fixture stderr\n"
    assert len(json.loads((tmp_path / "run/event-timing.json").read_text())) == 1
    assert json.loads((tmp_path / "run/usage.json").read_text()) is None


def test_timeout_preserves_an_incomplete_unicode_event(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    partial = b'{"type":"item.started","text":"\xc3'
    _fake_cli(
        monkeypatch,
        tmp_path,
        f"""
        import os
        import time
        os.write(1, b'{{"type":"thread.started"}}\\n' + {partial!r})
        time.sleep(60)
        """,
    )
    with pytest.raises(AgentCheckError, match="agent timed out"):
        codex.run_codex(
            prompt="Interrupt output.",
            response_schema={},
            model="test-model",
            reasoning="low",
            workdir=tmp_path,
            temporary=tmp_path / "run",
            timeout_seconds=1,
        )
    assert (tmp_path / "run/stdout.jsonl").read_bytes().endswith(partial)
    assert len(json.loads((tmp_path / "run/event-timing.json").read_text())) == 1
    assert json.loads((tmp_path / "run/usage.json").read_text()) is None


def test_event_audit_preserves_json_and_counts_tool_payload() -> None:
    output = "\n".join(
        (
            json.dumps({"type": "thread.started", "thread_id": "test"}),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "type": "web_search",
                        "status": "completed",
                        "query": "Ontario court forms",
                    },
                }
            ),
            "not json",
        )
    )

    events = codex._json_events(output)

    assert len(events) == 2
    assert events[1]["item"]["query"] == "Ontario court forms"
    assert codex._tool_payload_bytes(events) > 0


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-specific")
@pytest.mark.parametrize("detached_child", (False, True))
def test_agent_timeout_is_bounded_and_stops_its_process_group(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    detached_child: bool,
) -> None:
    child_pid_path = tmp_path / "child.pid"
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        "\n".join(
            (
                f"#!{sys.executable}",
                "import os",
                "from pathlib import Path",
                "import subprocess",
                "import sys",
                "import time",
                "child = subprocess.Popen(",
                '    [sys.executable, "-c", "import time; time.sleep(60)"],',
                '    start_new_session=os.environ["DETACH_CHILD"] == "1",',
                ")",
                'Path(os.environ["AGENT_CHECK_CHILD_PID"]).write_text(str(child.pid))',
                'print(\'{"type":"thread.started"}\', flush=True)',
                "print('before timeout', file=sys.stderr, flush=True)",
                "time.sleep(60)",
            )
        ),
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    monkeypatch.setattr(
        "agent_checks.codex.shutil.which",
        lambda _: str(fake_codex),
    )
    monkeypatch.setenv("AGENT_CHECK_CHILD_PID", str(child_pid_path))
    monkeypatch.setenv("DETACH_CHILD", "1" if detached_child else "0")

    started = time.monotonic()
    with pytest.raises(AgentCheckError, match="agent timed out"):
        codex.run_codex(
            prompt="Wait.",
            response_schema={},
            model="test-model",
            reasoning="low",
            workdir=tmp_path,
            temporary=tmp_path / "agent",
            timeout_seconds=1,
        )
    assert time.monotonic() - started < 4
    assert json.loads((tmp_path / "agent/stdout.jsonl").read_text()) == {
        "type": "thread.started"
    }
    assert (tmp_path / "agent/stderr.log").read_text() == "before timeout\n"
    assert len(json.loads((tmp_path / "agent/event-timing.json").read_text())) == 1

    child_pid = int(child_pid_path.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 2
    while _process_exists(child_pid) and time.monotonic() < deadline:
        if detached_child:
            break
        time.sleep(0.05)
    try:
        assert _process_exists(child_pid) is detached_child
    finally:
        if _process_exists(child_pid):
            os.kill(child_pid, signal.SIGKILL)


def _process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True
