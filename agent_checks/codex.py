from __future__ import annotations

import json
import locale
import os
import selectors
import shutil
import signal
import subprocess
import sys
import time
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

_TERMINATION_GRACE_SECONDS = 1.0


@dataclass(frozen=True, slots=True)
class McpResult:
    structured_content: object
    call_index: int | None = None
    tool_name: str | None = None


@dataclass(frozen=True, slots=True)
class AgentRun:
    response: dict[str, Any]
    elapsed_seconds: float
    tool_calls: tuple[str, ...] = ()
    failed_tool_calls: tuple[str, ...] = ()
    mcp_results: tuple[McpResult, ...] = ()
    event_log: tuple[dict[str, Any], ...] = ()
    event_log_sha256: str = ""
    event_log_bytes: int = 0
    tool_payload_bytes: int = 0
    response_bytes: int = 0
    # Local receipt offsets into event_log, not server-reported tool durations.
    event_timing: tuple[dict[str, Any], ...] = ()
    usage: dict[str, int | None] | None = None


@dataclass(frozen=True, slots=True)
class StdioMcpServer:
    name: str
    command: str
    args: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class HttpMcpServer:
    name: str
    url: str
    http_headers: tuple[tuple[str, str], ...] = ()


class AgentCheckError(RuntimeError):
    pass


def run_codex(
    *,
    prompt: str,
    response_schema: dict[str, Any],
    model: str,
    reasoning: str,
    workdir: Path,
    temporary: Path,
    timeout_seconds: int,
    enable_web: bool = False,
    mcp_server: StdioMcpServer | HttpMcpServer | None = None,
    login_method: Literal["chatgpt"] | None = None,
) -> AgentRun:
    if os.name != "posix":
        raise AgentCheckError("agent benchmark runner requires POSIX process groups")
    codex = shutil.which("codex")
    if codex is None:
        raise AgentCheckError("codex CLI is not available")

    temporary.mkdir(parents=True, exist_ok=True)
    schema_path = temporary / "response.schema.json"
    response_path = temporary / "response.json"
    schema_path.write_text(json.dumps(response_schema), encoding="utf-8")
    command = [
        codex,
        "--model",
        model,
        "--config",
        f'model_reasoning_effort="{reasoning}"',
        "--config",
        'web_search="live"' if enable_web else 'web_search="disabled"',
        "--config",
        "features.shell_tool=false",
        "--config",
        "features.multi_agent=false",
        "--config",
        "features.apps=false",
        "--config",
        "project_doc_max_bytes=0",
        "--config",
        "skills.include_instructions=false",
        "--sandbox",
        "read-only",
        "--ask-for-approval",
        "never",
    ]
    model_catalog = os.environ.get("ONTARIO_BENCHMARK_MODEL_CATALOG")
    if model_catalog:
        command.extend(("--config", "model_catalog_json=" + json.dumps(model_catalog)))
    child_env = None
    if login_method is not None:
        if login_method != "chatgpt":
            raise ValueError("unsupported agent login method")
        command.extend(("--config", 'forced_login_method="chatgpt"'))
        child_env = os.environ.copy()
        child_env.pop("CODEX_API_KEY", None)
        child_env.pop("OPENAI_API_KEY", None)
    if isinstance(mcp_server, StdioMcpServer):
        command.extend(
            (
                "--config",
                f"mcp_servers.{mcp_server.name}.command="
                + json.dumps(mcp_server.command),
                "--config",
                f"mcp_servers.{mcp_server.name}.args="
                + json.dumps(list(mcp_server.args)),
            )
        )
    elif isinstance(mcp_server, HttpMcpServer):
        command.extend(
            (
                "--config",
                f"mcp_servers.{mcp_server.name}.url=" + json.dumps(mcp_server.url),
            )
        )
        if mcp_server.http_headers:
            headers = ", ".join(
                f"{json.dumps(key, ensure_ascii=False)} = "
                f"{json.dumps(value, ensure_ascii=False)}"
                for key, value in mcp_server.http_headers
            )
            command.extend(
                (
                    "--config",
                    f"mcp_servers.{mcp_server.name}.http_headers={{ {headers} }}",
                )
            )
    if mcp_server is not None:
        # A retrieval comparison must not begin with its assigned tools absent.
        # Optional servers may miss the CLI's initial tool-catalogue grace period.
        command.extend(
            (
                "--config",
                f"mcp_servers.{mcp_server.name}.required=true",
            )
        )
    command.extend(
        (
            "--cd",
            str(workdir),
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
            "--ignore-user-config",
            "--color",
            "never",
            "--json",
            "--output-schema",
            str(schema_path),
            "--output-last-message",
            str(response_path),
            prompt,
        )
    )

    started = time.monotonic()
    process = subprocess.Popen(
        command,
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
        )
    except subprocess.TimeoutExpired as error:
        raise AgentCheckError(
            f"agent timed out after {timeout_seconds} seconds"
        ) from error
    except BaseException:
        with suppress(OSError, ValueError):
            _finish_timed_out_process(process)
        raise
    completed = subprocess.CompletedProcess(
        command,
        process.returncode,
        stdout,
        stderr,
    )
    if completed.returncode != 0 or not response_path.is_file():
        detail = "\n".join(
            part[-4000:]
            for part in (completed.stdout, completed.stderr)
            if part.strip()
        )
        raise AgentCheckError(
            f"agent exited with code {completed.returncode}: {detail}"
        )
    try:
        response = json.loads(response_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AgentCheckError("agent did not return valid JSON") from error
    if not isinstance(response, dict):
        raise AgentCheckError("agent response is not a JSON object")

    event_log = _json_events(completed.stdout)
    tool_calls, failed_tool_calls, mcp_results = _completed_tools(completed.stdout)
    return AgentRun(
        response=response,
        elapsed_seconds=elapsed,
        tool_calls=tool_calls,
        failed_tool_calls=failed_tool_calls,
        mcp_results=mcp_results,
        event_log=event_log,
        event_log_sha256=sha256(completed.stdout.encode()).hexdigest(),
        event_log_bytes=len(completed.stdout.encode()),
        tool_payload_bytes=_tool_payload_bytes(event_log),
        response_bytes=len(
            json.dumps(
                response,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ),
        event_timing=event_timing,
        usage=_turn_usage(event_log),
    )


def _capture_process(
    process: subprocess.Popen[bytes],
    *,
    started: float,
    timeout_seconds: int,
    directory: Path,
) -> tuple[str, str, tuple[dict[str, Any], ...], float]:
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    pending = bytearray()
    pending_received_at = started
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

    with (
        selectors.DefaultSelector() as selector,
        (directory / "stdout.jsonl").open("wb") as stdout_file,
        (directory / "stderr.log").open("wb") as stderr_file,
    ):
        files = {"stdout": stdout_file, "stderr": stderr_file}

        def record(channel: str, data: bytes) -> None:
            nonlocal pending_received_at
            received_at = time.monotonic()
            captured[channel].extend(data)
            files[channel].write(data)
            files[channel].flush()
            if channel == "stdout" and data:
                pending_received_at = received_at
                pending.extend(data)
                while (boundary := pending.find(b"\n")) >= 0:
                    record_line(bytes(pending[:boundary]), received_at)
                    del pending[: boundary + 1]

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
            process.wait(timeout=max(0, deadline - time.monotonic()))
            elapsed = time.monotonic() - started
        except BaseException:
            stdout_tail, stderr_tail = _finish_timed_out_process(process)
            record("stdout", stdout_tail)
            record("stderr", stderr_tail)
            raise
        finally:
            if pending:
                record_line(bytes(pending), pending_received_at)
            for pipe in (process.stdout, process.stderr):
                if pipe is not None:
                    pipe.close()
            (directory / "event-timing.json").write_text(
                json.dumps(event_timing, indent=2), encoding="utf-8"
            )
            (directory / "usage.json").write_text(
                json.dumps(_turn_usage(tuple(events)), indent=2),
                encoding="utf-8",
            )
    # Match the universal-newline decoding previously performed by communicate.
    stdout, stderr = (
        captured[channel].decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
        for channel in ("stdout", "stderr")
    )
    return stdout, stderr, tuple(event_timing), elapsed


def _turn_usage(events: tuple[dict[str, Any], ...]) -> dict[str, int | None] | None:
    # Preserve the last completed turn's counters; do not sum possibly cumulative usage.
    completed = next(
        (event for event in reversed(events) if event.get("type") == "turn.completed"),
        None,
    )
    if completed is None:
        return None
    usage = completed.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    return {
        field: (
            value
            if isinstance(value := usage.get(field), int)
            and not isinstance(value, bool)
            and value >= 0
            else None
        )
        for field in (
            "input_tokens",
            "cached_input_tokens",
            "output_tokens",
            "reasoning_output_tokens",
        )
    }


def _finish_timed_out_process(
    process: subprocess.Popen[bytes],
) -> tuple[bytes, bytes]:
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    try:
        return process.communicate(timeout=_TERMINATION_GRACE_SECONDS)
    except subprocess.TimeoutExpired as error:
        if process.stdout is not None:
            process.stdout.close()
        if process.stderr is not None:
            process.stderr.close()
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=_TERMINATION_GRACE_SECONDS)
        return error.output or b"", error.stderr or b""


def _completed_tools(
    output: str,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[McpResult, ...]]:
    calls: list[str] = []
    failed_calls: list[str] = []
    mcp_results: list[McpResult] = []
    mcp_call_index = 0
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get("type") != "item.completed":
            continue
        item = event.get("item")
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "mcp_tool_call":
            mcp_call_index += 1
            server = item.get("server")
            tool = item.get("tool")
            tool_name = (
                f"{server}.{tool}"
                if isinstance(server, str) and isinstance(tool, str)
                else "malformed_mcp_tool_call"
            )
            if item.get("status") == "failed":
                failed_calls.append(tool_name)
                continue
            calls.append(tool_name)
            result = item.get("result")
            structured_content = (
                result.get("structured_content") if isinstance(result, dict) else None
            )
            mcp_results.append(
                McpResult(
                    structured_content=structured_content,
                    call_index=mcp_call_index,
                    tool_name=tool_name,
                )
            )
        elif item_type == "web_search":
            if item.get("status") == "failed":
                failed_calls.append("web_search")
            else:
                calls.append("web_search")
        elif isinstance(item_type, str) and item_type not in {
            "agent_message",
            "reasoning",
            "todo_list",
        }:
            if item.get("status") == "failed":
                failed_calls.append(item_type)
            else:
                calls.append(item_type)
    return tuple(calls), tuple(failed_calls), tuple(mcp_results)


def _json_events(output: str) -> tuple[dict[str, Any], ...]:
    events: list[dict[str, Any]] = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return tuple(events)


def _tool_payload_bytes(events: tuple[dict[str, Any], ...]) -> int:
    total = 0
    for event in events:
        if event.get("type") != "item.completed":
            continue
        item = event.get("item")
        if not isinstance(item, dict) or item.get("type") in {
            "agent_message",
            "reasoning",
            "todo_list",
        }:
            continue
        total += len(
            json.dumps(
                item,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        )
    return total
