from __future__ import annotations

import json
from collections.abc import Collection, Iterator
from typing import Any
from urllib.parse import urlparse

from . import claude_code
from .codex import AgentRun


def agent_report(
    run: AgentRun,
    *,
    model: str,
    reasoning: str,
    score: int,
    score_maximum: int,
    failures: Collection[str],
    score_name: str = "score",
) -> dict[str, Any]:
    failure_list = list(failures)
    return {
        "model": model,
        "reasoning": reasoning,
        "passed": not failure_list,
        score_name: score,
        f"{score_name}_maximum": score_maximum,
        "failures": failure_list,
        **execution_metrics(run),
        "response": run.response,
    }


def execution_metrics(run: AgentRun) -> dict[str, Any]:
    """Keep one compact execution receipt in the caller's report."""

    return {
        "elapsed_seconds": round(run.elapsed_seconds, 3),
        "tool_calls": list(run.tool_calls),
        "failed_tool_calls": list(run.failed_tool_calls),
        "usage": run.usage,
        "tool_metrics": tool_metrics(run),
        "execution_audit": {
            "mcp_evidence_scope": "Host-side MCP results; model-visible output "
            "and client truncation are not captured by the exec event log.",
            "event_log_sha256": run.event_log_sha256 or None,
            "event_log_bytes": run.event_log_bytes,
            "tool_payload_bytes": run.tool_payload_bytes,
            "response_bytes": run.response_bytes,
        },
    }


def tool_metrics(run: AgentRun) -> dict[str, Any]:
    """Summarize observed call boundaries without retaining retrieved payloads."""

    received = {
        entry["event_index"]: entry["elapsed_seconds"] for entry in run.event_timing
    }
    pending: dict[str, dict[str, Any]] = {}
    calls: list[dict[str, Any]] = []
    for index, event in enumerate(run.event_log):
        for boundary, call_id, tool, failed, payload in _tool_boundaries(event):
            if boundary == "started":
                pending[call_id] = {
                    "id": call_id,
                    "tool": tool,
                    "started_seconds": received.get(index),
                }
                continue
            if call_id in pending:
                row = pending.pop(call_id)
            elif tool is not None:
                row = {"id": call_id, "tool": tool, "started_seconds": None}
            else:
                continue
            ended = received.get(index)
            started = row["started_seconds"]
            row.update(
                completed=True,
                failed=failed,
                finished_seconds=ended,
                elapsed_seconds=(
                    max(0.0, ended - started)
                    if ended is not None and started is not None
                    else None
                ),
                response_bytes=(
                    len(
                        json.dumps(
                            payload, ensure_ascii=False, separators=(",", ":")
                        ).encode()
                    )
                    if payload is not None
                    else None
                ),
            )
            calls.append(row)
    calls.extend(
        {
            **row,
            "completed": False,
            "failed": None,
            "finished_seconds": None,
            "elapsed_seconds": None,
            "response_bytes": None,
        }
        for row in pending.values()
    )
    by_tool = {}
    for tool in sorted({row["tool"] for row in calls}):
        selected = [row for row in calls if row["tool"] == tool]
        timed = [
            row["elapsed_seconds"]
            for row in selected
            if row["elapsed_seconds"] is not None
        ]
        sizes = [
            row["response_bytes"]
            for row in selected
            if row["response_bytes"] is not None
        ]
        by_tool[tool] = {
            "calls": len(selected),
            "failures": sum(row["failed"] is True for row in selected),
            "incomplete": sum(not row["completed"] for row in selected),
            "timed_calls": len(timed),
            "summed_call_seconds": sum(timed) if timed else None,
            "sized_responses": len(sizes),
            "response_bytes": sum(sizes) if sizes else None,
        }
    return {
        "timing_scope": "Client-observed event intervals, including transport; "
        "overlapping calls are summed, not treated as answer wall time.",
        "response_size_scope": "UTF-8 JSON of host-side result or error, "
        "before any model-visible selection or truncation; "
        "unavailable web payload sizes remain null.",
        "calls": calls,
        "by_tool": by_tool,
    }


def _tool_boundaries(
    event: dict[str, Any],
) -> Iterator[tuple[str, str, str | None, bool | None, object]]:
    """Yield Codex item or Claude Code content-block call boundaries."""

    item = event.get("item")
    if not isinstance(item, dict):
        for boundary, call_id, block in claude_code.tool_boundaries(event):
            if boundary == "completed":
                # A result names no tool; results of untracked calls are skipped.
                yield (
                    boundary,
                    call_id,
                    None,
                    claude_code.tool_result_failed(block),
                    block.get("content"),
                )
            elif block.get("name") != claude_code.ANSWER_TOOL:
                yield (
                    boundary,
                    call_id,
                    claude_code.tool_name(block.get("name")),
                    None,
                    None,
                )
        return
    if item.get("type") in {None, "agent_message", "reasoning", "todo_list"}:
        return
    kind = item["type"]
    tool = (
        f"{item.get('server')}.{item.get('tool')}" if kind == "mcp_tool_call" else kind
    )
    item_id = item.get("id")
    if not isinstance(item_id, str):
        return
    if event.get("type") == "item.started":
        yield "started", item_id, tool, None, None
    elif event.get("type") == "item.completed":
        result = item.get("result")
        failed = (
            item.get("status") == "failed"
            or item.get("error") is not None
            or (
                isinstance(result, dict)
                and bool(result.get("is_error") or result.get("isError"))
            )
        )
        payload = result if result is not None else item.get("error")
        yield "completed", item_id, tool, failed, payload


def compare_runs(
    first_name: str,
    first_run: AgentRun,
    first_score: int,
    second_name: str,
    second_run: AgentRun,
    second_score: int,
) -> dict[str, str | float]:
    if first_score == second_score:
        higher_score = "tie"
    elif first_score > second_score:
        higher_score = first_name
    else:
        higher_score = second_name
    if first_run.elapsed_seconds == second_run.elapsed_seconds:
        faster_arm = "tie"
    elif first_run.elapsed_seconds < second_run.elapsed_seconds:
        faster_arm = first_name
    else:
        faster_arm = second_name
    return {
        "higher_common_score": higher_score,
        "faster_arm": faster_arm,
        "elapsed_difference_seconds": round(
            abs(first_run.elapsed_seconds - second_run.elapsed_seconds), 3
        ),
    }


def is_official_source_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlparse(value)
    if parsed.scheme.casefold() != "https":
        return False
    hostname = (parsed.hostname or "").casefold().removeprefix("www.")
    return (
        hostname == "ontario.ca"
        or hostname.endswith(".ontario.ca")
        or hostname == "ontariocourts.ca"
        or hostname.endswith(".ontariocourts.ca")
        or hostname == "ontariocourtforms.on.ca"
        or hostname.endswith(".ontariocourtforms.on.ca")
        or hostname == "publicationban.scj-csj.ca"
        or hostname == "fct-cf.ca"
        or hostname.endswith(".fct-cf.ca")
        or hostname == "fca-caf.ca"
        or hostname.endswith(".fca-caf.ca")
        or hostname
        in {
            "ised-isde.canada.ca",
            "laws-lois.justice.gc.ca",
            "laws.justice.gc.ca",
        }
    )
