from __future__ import annotations

import json
import locale
import os
import selectors
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from .codex import (
    AgentCheckError,
    AgentRun,
    McpResult,
    StdioMcpServer,
    _finish_timed_out_process,
    _json_events,
)

WEB_TOOLS = ("WebSearch", "WebFetch")
ANSWER_TOOL = "StructuredOutput"
# A desktop host exports nested-session markers, credentials, an effort override
# and non-blocking MCP startup. None of them may reach an answering session.
_HOST_PREFIXES = ("ANTHROPIC_", "CLAUDE", "MCP_")
_HOST_NAMES = frozenset(("USE_LOCAL_OAUTH", "USE_STAGING_OAUTH"))
_ISOLATION_ENV = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}
_WEB_TOOL_NAMES = {"WebSearch": "web_search", "WebFetch": "web_fetch"}


def run_claude_code(
    *,
    prompt: str,
    response_schema: dict[str, Any],
    model: str,
    effort: str,
    workdir: Path,
    temporary: Path,
    timeout_seconds: int,
    enable_web: bool = False,
    mcp_server: StdioMcpServer | None = None,
    config_dir: Path | None = None,
    provider: Literal["anthropic", "bedrock"] = "anthropic",
    api_key_file: Path | None = None,
    aws_region: str | None = None,
) -> AgentRun:
    """Answer once in Claude Code print mode with only the assigned retrieval.

    A dedicated ``config_dir`` keeps per-directory state apart from the caller's
    own Claude Code configuration. Anthropic runs read their key from
    ``api_key_file`` when given; Bedrock runs use the ambient AWS credentials.
    """

    if os.name != "posix":
        raise AgentCheckError("agent benchmark runner requires POSIX process groups")
    claude = shutil.which("claude")
    if claude is None:
        raise AgentCheckError("claude CLI is not available")
    if provider == "bedrock" and (aws_region is None or api_key_file is not None):
        raise ValueError("Bedrock runs need an AWS region and no Anthropic key")

    temporary.mkdir(parents=True, exist_ok=True)
    response_path = temporary / "response.json"
    allowed = list(WEB_TOOLS) if enable_web else []
    command = [
        claude,
        "--print",
        prompt,
        "--model",
        model,
        "--effort",
        effort,
        "--output-format",
        "stream-json",
        "--verbose",
        "--json-schema",
        # The CLI validator does not load the draft 2020-12 metaschema; the
        # constraints themselves are unchanged.
        json.dumps({k: v for k, v in response_schema.items() if k != "$schema"}),
        "--tools",
        ",".join(WEB_TOOLS) if enable_web else "",
        "--permission-mode",
        "dontAsk",
        "--setting-sources",
        "",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--strict-mcp-config",
    ]
    if mcp_server is not None:
        config_path = temporary / "mcp.json"
        config_path.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        mcp_server.name: {
                            "type": "stdio",
                            "command": mcp_server.command,
                            "args": list(mcp_server.args),
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        command.extend(("--mcp-config", str(config_path)))
        allowed.append(f"mcp__{mcp_server.name}")
    if allowed:
        command.extend(("--allowedTools", ",".join(allowed)))
    child_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(_HOST_PREFIXES) and key not in _HOST_NAMES
    }
    child_env.update(_ISOLATION_ENV)
    if config_dir is not None:
        child_env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    if provider == "bedrock":
        assert aws_region is not None
        child_env.update(CLAUDE_CODE_USE_BEDROCK="1", AWS_REGION=aws_region)
    elif api_key_file is not None:
        child_env["ANTHROPIC_API_KEY"] = api_key_file.read_text(
            encoding="utf-8"
        ).strip()

    started = time.monotonic()
    process = subprocess.Popen(
        command,
        cwd=workdir,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        env=child_env,
    )
    try:
        stdout, stderr, event_timing, elapsed = _capture_process(
            process,
            started=started,
            timeout_seconds=timeout_seconds,
            directory=temporary,
            model=model,
            check_event=_startup_check(enable_web=enable_web, mcp_server=mcp_server),
        )
    except subprocess.TimeoutExpired as error:
        raise AgentCheckError(
            f"agent timed out after {timeout_seconds} seconds"
        ) from error
    except BaseException:
        with suppress(OSError, ValueError):
            _finish_timed_out_process(process)
        raise

    event_log = _json_events(stdout)
    result = _final_result(event_log)
    if (
        process.returncode != 0
        or result is None
        or result.get("is_error") is not False
        or result.get("subtype") != "success"
    ):
        summary: object = (
            {
                key: result.get(key)
                for key in (
                    "subtype",
                    "is_error",
                    "result",
                    "api_error_status",
                    "terminal_reason",
                    "errors",
                )
            }
            if result is not None
            else "no result event"
        )
        detail = "\n".join(
            part[-4000:]
            for part in (json.dumps(summary, ensure_ascii=False), stderr)
            if part.strip()
        )
        raise AgentCheckError(f"agent exited with code {process.returncode}: {detail}")
    response = result.get("structured_output")
    if not isinstance(response, dict):
        raise AgentCheckError("agent did not return a structured JSON object")
    response_path.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")

    tool_calls, failed_tool_calls, mcp_results, payload_bytes = _completed_tools(
        event_log
    )
    return AgentRun(
        response=response,
        elapsed_seconds=elapsed,
        tool_calls=tool_calls,
        failed_tool_calls=failed_tool_calls,
        mcp_results=mcp_results,
        event_log=event_log,
        event_log_sha256=sha256(stdout.encode()).hexdigest(),
        event_log_bytes=len(stdout.encode()),
        tool_payload_bytes=payload_bytes,
        response_bytes=len(
            json.dumps(
                response,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ),
        event_timing=event_timing,
        usage=_result_usage(event_log, model),
    )


def tool_name(name: object) -> str:
    """Name a Claude Code tool as the shared benchmark reports do."""

    if not isinstance(name, str):
        return "malformed_tool_call"
    if name.startswith("mcp__"):
        server, separator, tool = name.removeprefix("mcp__").partition("__")
        if separator and server and tool:
            return f"{server}.{tool}"
    return _WEB_TOOL_NAMES.get(name, name)


def tool_boundaries(
    event: dict[str, Any],
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Yield tool call starts and results from one stream event."""

    message = event.get("message")
    if event.get("type") not in {"assistant", "user"} or not isinstance(message, dict):
        return
    content = message.get("content")
    for block in content if isinstance(content, list) else ():
        if not isinstance(block, dict) or not isinstance(block.get("type"), str):
            continue
        if block["type"] in {"tool_use", "server_tool_use"}:
            if isinstance(block.get("id"), str):
                yield "started", block["id"], block
        elif block["type"].endswith("tool_result") and isinstance(
            block.get("tool_use_id"), str
        ):
            yield "completed", block["tool_use_id"], block


def tool_result_failed(block: dict[str, Any]) -> bool:
    content = block.get("content")
    return block.get("is_error") is True or (
        isinstance(content, dict) and str(content.get("type", "")).endswith("_error")
    )


def _startup_check(
    *,
    enable_web: bool,
    mcp_server: StdioMcpServer | None,
) -> Callable[[dict[str, Any]], None]:
    allowed = {ANSWER_TOOL, *(WEB_TOOLS if enable_web else ())}
    prefix = f"mcp__{mcp_server.name}__" if mcp_server is not None else None

    def check(event: dict[str, Any]) -> None:
        # A retrieval comparison must not begin with its assigned tools absent
        # or with unrelated tools present.
        if event.get("type") != "system" or event.get("subtype") != "init":
            return
        tools = event.get("tools")
        servers = event.get("mcp_servers")
        if not isinstance(tools, list) or not isinstance(servers, list):
            raise AgentCheckError("agent startup did not report its tool catalogue")
        unexpected = [
            tool
            for tool in tools
            if tool not in allowed
            and not (prefix is not None and str(tool).startswith(prefix))
        ]
        if unexpected or not allowed <= set(tools):
            raise AgentCheckError(
                "agent started with an unexpected tool catalogue: "
                + ", ".join(map(str, tools))
            )
        if mcp_server is not None:
            status = next(
                (
                    server.get("status")
                    for server in servers
                    if isinstance(server, dict)
                    and server.get("name") == mcp_server.name
                ),
                None,
            )
            if status != "connected" or not any(
                str(tool).startswith(str(prefix)) for tool in tools
            ):
                raise AgentCheckError(
                    f"assigned MCP server {mcp_server.name} did not start: {status}"
                )

    return check


def _capture_process(
    process: subprocess.Popen[bytes],
    *,
    started: float,
    timeout_seconds: int,
    directory: Path,
    model: str,
    check_event: Callable[[dict[str, Any]], None],
) -> tuple[str, str, tuple[dict[str, Any], ...], float]:
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    pending = bytearray()
    events: list[dict[str, Any]] = []
    event_timing: list[dict[str, Any]] = []
    encoding = "utf-8" if sys.flags.utf8_mode else locale.getencoding()

    def record_line(line: bytes, received_at: float) -> None:
        try:
            decoded = line.decode(encoding)
        except UnicodeDecodeError:
            return
        for event in _json_events(decoded):
            events.append(event)
            event_timing.append(
                {
                    "event_index": len(event_timing),
                    "elapsed_seconds": received_at - started,
                }
            )
            check_event(event)

    with (
        selectors.DefaultSelector() as selector,
        (directory / "stdout.jsonl").open("wb") as stdout_file,
        (directory / "stderr.log").open("wb") as stderr_file,
    ):
        files = {"stdout": stdout_file, "stderr": stderr_file}

        def record(channel: str, data: bytes, *, parse: bool = True) -> None:
            received_at = time.monotonic()
            captured[channel].extend(data)
            files[channel].write(data)
            files[channel].flush()
            if channel == "stdout" and data and parse:
                pending.extend(data)
                while (boundary := pending.find(b"\n")) >= 0:
                    line = bytes(pending[:boundary])
                    del pending[: boundary + 1]
                    record_line(line, received_at)

        for channel, pipe in (("stdout", process.stdout), ("stderr", process.stderr)):
            assert pipe is not None
            selector.register(pipe, selectors.EVENT_READ, channel)
        deadline = started + timeout_seconds
        try:
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(process.args, timeout_seconds)
                for key, _ in selector.select(remaining):
                    data = os.read(key.fd, 65536)
                    if data:
                        record(key.data, data)
                    else:
                        selector.unregister(key.fileobj)
            if pending:
                line = bytes(pending)
                pending.clear()
                record_line(line, time.monotonic())
            process.wait(timeout=max(0, deadline - time.monotonic()))
            elapsed = time.monotonic() - started
        except BaseException:
            stdout_tail, stderr_tail = _finish_timed_out_process(process)
            record("stdout", stdout_tail, parse=False)
            record("stderr", stderr_tail, parse=False)
            raise
        finally:
            for pipe in (process.stdout, process.stderr):
                if pipe is not None:
                    pipe.close()
            (directory / "event-timing.json").write_text(
                json.dumps(event_timing, indent=2), encoding="utf-8"
            )
            (directory / "usage.json").write_text(
                json.dumps(_result_usage(tuple(events), model), indent=2),
                encoding="utf-8",
            )
    stdout, stderr = (
        captured[channel].decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
        for channel in ("stdout", "stderr")
    )
    return stdout, stderr, tuple(event_timing), elapsed


def _final_result(events: tuple[dict[str, Any], ...]) -> dict[str, Any] | None:
    return next(
        (event for event in reversed(events) if event.get("type") == "result"),
        None,
    )


def _count(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _total(values: list[int | None]) -> int | None:
    # One unknown counter makes the total unknown rather than smaller.
    if not values or any(value is None for value in values):
        return None
    return sum(value for value in values if value is not None)


def _result_usage(
    events: tuple[dict[str, Any], ...],
    model: str,
) -> dict[str, int | None] | None:
    """Total every model the answer used, showing other models separately."""

    result = _final_result(events)
    if result is None:
        return None
    by_model = result.get("modelUsage")
    rows = (
        {
            str(name): row if isinstance(row, dict) else {}
            for name, row in by_model.items()
        }
        if isinstance(by_model, dict)
        else {}
    )
    inputs = {
        name: _total(
            [
                _count(row.get("inputTokens")),
                _count(row.get("cacheReadInputTokens")),
                _count(row.get("cacheCreationInputTokens")),
            ]
        )
        for name, row in rows.items()
    }
    other = [name for name in rows if name != model]
    usage = result.get("usage")
    details = usage.get("output_tokens_details") if isinstance(usage, dict) else None
    server_tools = usage.get("server_tool_use") if isinstance(usage, dict) else None
    return {
        "input_tokens": _total(list(inputs.values())),
        "cached_input_tokens": _total(
            [_count(row.get("cacheReadInputTokens")) for row in rows.values()]
        ),
        "cache_creation_input_tokens": _total(
            [_count(row.get("cacheCreationInputTokens")) for row in rows.values()]
        ),
        "output_tokens": _total(
            [_count(row.get("outputTokens")) for row in rows.values()]
        ),
        "reasoning_output_tokens": (
            _count(details.get("thinking_tokens"))
            if isinstance(details, dict)
            else None
        ),
        "other_model_input_tokens": (
            _total([inputs[name] for name in other]) if other else 0 if rows else None
        ),
        "other_model_output_tokens": (
            _total([_count(rows[name].get("outputTokens")) for name in other])
            if other
            else 0
            if rows
            else None
        ),
        "web_search_requests": _total(
            [_count(row.get("webSearchRequests")) for row in rows.values()]
        ),
        "web_fetch_requests": (
            _count(server_tools.get("web_fetch_requests"))
            if isinstance(server_tools, dict)
            else None
        ),
    }


def _completed_tools(
    events: tuple[dict[str, Any], ...],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[McpResult, ...], int]:
    """Pair retrieval calls with their results; the answer tool is excluded."""

    started: dict[str, tuple[str, bool]] = {}
    calls: list[str] = []
    failed_calls: list[str] = []
    mcp_results: list[McpResult] = []
    mcp_call_index = 0
    payload_bytes = 0
    for event in events:
        for boundary, call_id, block in tool_boundaries(event):
            if boundary == "started":
                raw_name = block.get("name")
                if raw_name != ANSWER_TOOL:
                    started[call_id] = (
                        tool_name(raw_name),
                        str(raw_name).startswith("mcp__"),
                    )
                continue
            if call_id not in started:
                continue
            name, is_mcp = started.pop(call_id)
            payload_bytes += len(
                json.dumps(
                    block,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            )
            if is_mcp:
                mcp_call_index += 1
            if tool_result_failed(block):
                failed_calls.append(name)
                continue
            calls.append(name)
            if is_mcp:
                mcp_results.append(
                    McpResult(
                        structured_content=_json_object(block.get("content")),
                        call_index=mcp_call_index,
                        tool_name=name,
                    )
                )
    return tuple(calls), tuple(failed_calls), tuple(mcp_results), payload_bytes


def _json_object(content: object) -> object:
    """Recover a JSON result from its text; readable results stay unstructured."""

    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict):
        content = content[0].get("text")
    if not isinstance(content, str):
        return None
    try:
        value = json.loads(content)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None
