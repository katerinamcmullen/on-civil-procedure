from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from textwrap import dedent
from typing import Any

import pytest

from agent_checks.claude_code import run_claude_code
from agent_checks.codex import AgentCheckError, StdioMcpServer
from agent_checks.reporting import execution_metrics

MODEL = "claude-test-model"
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["answer"],
}


def _fake_cli(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    events: list[dict[str, Any]],
    *,
    pause_after_init: float = 0.0,
) -> Path:
    """Record the invocation, then stream fixed events with a pause after init."""

    record = tmp_path / "invocation.json"
    executable = tmp_path / "claude"
    executable.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json
            import os
            import sys
            import time
            from pathlib import Path
            config = (
                json.loads(Path(sys.argv[sys.argv.index('--mcp-config') + 1]).read_text())
                if '--mcp-config' in sys.argv else None
            )
            Path({str(record)!r}).write_text(json.dumps({{
                'argv': sys.argv[1:],
                'cwd': os.getcwd(),
                'environment': dict(os.environ),
                'stdin_is_null': os.path.samestat(os.fstat(0), os.stat(os.devnull)),
                'mcp_config': config,
            }}))
            for index, event in enumerate(json.loads({json.dumps(events)!r})):
                print(json.dumps(event), flush=True)
                if index == 0:
                    time.sleep({pause_after_init!r})
            """
        ),
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setattr(
        "agent_checks.claude_code.shutil.which", lambda _: str(executable)
    )
    return record


def _init(tools: list[str], servers: list[dict[str, str]]) -> dict[str, Any]:
    return {"type": "system", "subtype": "init", "tools": tools, "mcp_servers": servers}


def _call(call_id: str, name: str, **arguments: object) -> dict[str, Any]:
    return {
        "type": "assistant",
        "message": {
            "model": MODEL,
            "content": [
                {"type": "tool_use", "id": call_id, "name": name, "input": arguments}
            ],
        },
    }


def _reply(call_id: str, text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "type": "user",
        "message": {
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "content": [{"type": "text", "text": text}],
                    "is_error": is_error,
                }
            ]
        },
    }


def _result(answer: dict[str, Any], **changes: object) -> dict[str, Any]:
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "structured_output": answer,
        "usage": {
            "input_tokens": 10,
            "output_tokens": 7,
            "output_tokens_details": {"thinking_tokens": 3},
            "server_tool_use": {"web_search_requests": 1, "web_fetch_requests": 0},
        },
        "modelUsage": {
            MODEL: {
                "inputTokens": 10,
                "cacheReadInputTokens": 100,
                "cacheCreationInputTokens": 20,
                "outputTokens": 7,
                "webSearchRequests": 1,
            },
            "claude-helper-model": {
                "inputTokens": 5,
                "cacheReadInputTokens": 0,
                "cacheCreationInputTokens": 0,
                "outputTokens": 2,
                "webSearchRequests": 0,
            },
        },
        **changes,
    }


def test_web_answer_is_isolated_and_counts_every_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    answer = {"answer": "Rule 1.01 names the Rules.", "sources": []}
    record = _fake_cli(
        monkeypatch,
        tmp_path,
        [
            _init(["StructuredOutput", "WebFetch", "WebSearch"], []),
            _call("search", "WebSearch", query="rule 1.01"),
            _reply("search", "results"),
            _call("fetch", "WebFetch", url="https://example.test"),
            _reply("fetch", "blocked", is_error=True),
            _call("answer", "StructuredOutput", **answer),
            _reply("answer", "Structured output provided successfully"),
            _result(answer),
        ],
    )
    for name, value in (
        ("CLAUDECODE", "1"),
        ("CLAUDE_CONFIG_DIR", "/host/config"),
        ("CLAUDE_EFFORT", "max"),
        ("ANTHROPIC_API_KEY", "host-only-key"),
        ("MCP_CONNECTION_NONBLOCKING", "true"),
        ("AGENT_CHECK_KEEP", "kept"),
    ):
        monkeypatch.setenv(name, value)
    key_file = tmp_path / "api-key"
    key_file.write_text("test-only-benchmark-key\n")
    workdir = tmp_path / "empty"
    workdir.mkdir()

    run = run_claude_code(
        prompt="Question?",
        response_schema=SCHEMA,
        model=MODEL,
        effort="high",
        workdir=workdir,
        temporary=tmp_path / "run",
        timeout_seconds=5,
        enable_web=True,
        api_key_file=key_file,
    )

    invocation = json.loads(record.read_text())
    argv = invocation["argv"]
    assert argv[:2] == ["--print", "Question?"]
    for option, value in (
        ("--model", MODEL),
        ("--effort", "high"),
        ("--tools", "WebSearch,WebFetch"),
        ("--allowedTools", "WebSearch,WebFetch"),
        ("--permission-mode", "dontAsk"),
        ("--setting-sources", ""),
    ):
        assert argv[argv.index(option) + 1] == value
    assert json.loads(argv[argv.index("--json-schema") + 1]) == {
        "type": "object",
        "required": ["answer"],
    }
    assert {"--strict-mcp-config", "--no-session-persistence"} <= set(argv)
    assert "--mcp-config" not in argv
    assert invocation["cwd"] == str(workdir.resolve())
    assert invocation["stdin_is_null"] is True
    environment = invocation["environment"]
    assert environment["AGENT_CHECK_KEEP"] == "kept"
    assert environment["ANTHROPIC_API_KEY"] == "test-only-benchmark-key"
    assert environment["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert not {
        "CLAUDECODE",
        "CLAUDE_CONFIG_DIR",
        "CLAUDE_EFFORT",
        "CLAUDE_CODE_USE_BEDROCK",
        "MCP_CONNECTION_NONBLOCKING",
    } & set(environment)

    assert run.response == answer
    assert json.loads((tmp_path / "run/response.json").read_text()) == answer
    assert run.tool_calls == ("web_search",)
    assert run.failed_tool_calls == ("web_fetch",)
    assert run.usage == {
        "input_tokens": 135,
        "cached_input_tokens": 100,
        "cache_creation_input_tokens": 20,
        "output_tokens": 9,
        "reasoning_output_tokens": 3,
        "other_model_input_tokens": 5,
        "other_model_output_tokens": 2,
        "web_search_requests": 1,
        "web_fetch_requests": 0,
    }
    assert json.loads((tmp_path / "run/usage.json").read_text()) == run.usage
    metrics = execution_metrics(run)["tool_metrics"]
    assert set(metrics["by_tool"]) == {"web_search", "web_fetch"}
    assert metrics["by_tool"]["web_fetch"]["failures"] == 1


def test_bedrock_mcp_answer_uses_only_its_connected_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    answer = {"answer": "See rule 1.01.", "sources": []}
    record = _fake_cli(
        monkeypatch,
        tmp_path,
        [
            _init(
                ["StructuredOutput", "mcp__ontario__search_palace"],
                [{"name": "ontario", "status": "connected"}],
            ),
            _call("first", "mcp__ontario__search_palace", query="rule 1.01"),
            _reply("first", json.dumps({"hits": []})),
            _call("second", "mcp__ontario__search_palace", query="rule 1.02"),
            _reply("second", "Readable result"),
            _result(answer),
        ],
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "host-only-key")

    run = run_claude_code(
        prompt="Question?",
        response_schema=SCHEMA,
        model=MODEL,
        effort="high",
        workdir=tmp_path,
        temporary=tmp_path / "run",
        timeout_seconds=5,
        mcp_server=StdioMcpServer("ontario", "python", ("-m", "fixture")),
        config_dir=tmp_path / "config",
        provider="bedrock",
        aws_region="us-east-1",
    )

    invocation = json.loads(record.read_text())
    environment = invocation["environment"]
    assert environment["CLAUDE_CONFIG_DIR"] == str(tmp_path / "config")
    assert environment["CLAUDE_CODE_USE_BEDROCK"] == "1"
    assert environment["AWS_REGION"] == "us-east-1"
    assert "ANTHROPIC_API_KEY" not in environment
    argv = invocation["argv"]
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--allowedTools") + 1] == "mcp__ontario"
    assert invocation["mcp_config"] == {
        "mcpServers": {
            "ontario": {"type": "stdio", "command": "python", "args": ["-m", "fixture"]}
        }
    }
    assert run.tool_calls == ("ontario.search_palace", "ontario.search_palace")
    assert [(item.call_index, item.structured_content) for item in run.mcp_results] == [
        (1, {"hits": []}),
        (2, None),
    ]


@pytest.mark.parametrize(
    ("tools", "status", "web", "message"),
    (
        (["StructuredOutput"], "failed", False, "did not start: failed"),
        (["StructuredOutput"], None, False, "did not start: None"),
        (
            ["StructuredOutput", "Bash", "mcp__ontario__search_palace"],
            "connected",
            False,
            "unexpected tool catalogue",
        ),
        (["StructuredOutput", "WebFetch"], None, True, "unexpected tool catalogue"),
    ),
)
def test_startup_without_the_assigned_tools_stops_before_answering(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tools: list[str],
    status: str | None,
    web: bool,
    message: str,
) -> None:
    servers = [] if status is None else [{"name": "ontario", "status": status}]
    _fake_cli(
        monkeypatch,
        tmp_path,
        [_init(tools, servers), _result({"answer": "too late", "sources": []})],
        pause_after_init=30,
    )
    started = time.monotonic()
    with pytest.raises(AgentCheckError, match=message):
        run_claude_code(
            prompt="Question?",
            response_schema=SCHEMA,
            model=MODEL,
            effort="high",
            workdir=tmp_path,
            temporary=tmp_path / "run",
            timeout_seconds=20,
            enable_web=web,
            mcp_server=None if web else StdioMcpServer("ontario", "python", ()),
        )
    assert time.monotonic() - started < 10
    assert not (tmp_path / "run/response.json").exists()
    assert json.loads((tmp_path / "run/stdout.jsonl").read_text())["subtype"] == "init"


def test_error_result_keeps_its_reason_and_unknown_usage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_cli(
        monkeypatch,
        tmp_path,
        [
            _init(["StructuredOutput", "WebFetch", "WebSearch"], []),
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "result": "Usage limit reached",
                "usage": {"input_tokens": 0},
                "modelUsage": {MODEL: {"inputTokens": 4}},
            },
        ],
    )
    with pytest.raises(AgentCheckError, match="Usage limit reached"):
        run_claude_code(
            prompt="Question?",
            response_schema=SCHEMA,
            model=MODEL,
            effort="high",
            workdir=tmp_path,
            temporary=tmp_path / "run",
            timeout_seconds=5,
            enable_web=True,
        )
    usage = json.loads((tmp_path / "run/usage.json").read_text())
    assert usage["input_tokens"] is None
    assert usage["output_tokens"] is None


def test_timeout_stops_the_answering_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_cli(
        monkeypatch,
        tmp_path,
        [_init(["StructuredOutput", "WebFetch", "WebSearch"], []), {"type": "late"}],
        pause_after_init=30,
    )
    started = time.monotonic()
    with pytest.raises(AgentCheckError, match="timed out after 1 seconds"):
        run_claude_code(
            prompt="Question?",
            response_schema=SCHEMA,
            model=MODEL,
            effort="high",
            workdir=tmp_path,
            temporary=tmp_path / "run",
            timeout_seconds=1,
            enable_web=True,
        )
    assert time.monotonic() - started < 10
    assert len(json.loads((tmp_path / "run/event-timing.json").read_text())) == 1
