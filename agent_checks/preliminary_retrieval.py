"""Run and assemble the broad paired-retrieval portion of the preview evaluation."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
from typing import Any

from .evaluator_identity import tracked_repository_identity
from .typed_mcp_results import PUBLIC_MCP_TOOL_NAMES

ROOT = Path(__file__).parents[1]
BENCHMARK_VERSION = "private-preview-retrieval-v1"


@dataclass(frozen=True, slots=True)
class SuiteRun:
    name: str
    module: str
    expected_questions: int
    arguments: tuple[str, ...] = ()


SUITES = (
    SuiteRun(
        "lawyer",
        "agent_checks.lawyer_research_benchmark",
        73,
        ("--per-question", "--suite", "breadth"),
    ),
    SuiteRun("lawyer-holdout-used", "agent_checks.lawyer_research_holdout", 6),
    SuiteRun(
        "operational-v1",
        "agent_checks.operational_research_benchmark",
        36,
    ),
    SuiteRun("operational", "agent_checks.operational_research_benchmark_v2", 100),
    SuiteRun("source-led", "agent_checks.source_led_research_benchmark", 52),
    SuiteRun(
        "civil-development",
        "agent_checks.civil_research_benchmark",
        40,
        ("--partition", "development"),
    ),
    SuiteRun(
        "civil-holdout-used",
        "agent_checks.civil_research_benchmark",
        24,
        ("--partition", "holdout"),
    ),
    SuiteRun("family", "agent_checks.family_research_benchmark", 96),
    SuiteRun(
        "criminal-development",
        "agent_checks.criminal_research_benchmark",
        107,
        ("--partition", "development"),
    ),
    SuiteRun(
        "criminal-holdout-used",
        "agent_checks.criminal_research_benchmark",
        24,
        ("--partition", "holdout"),
    ),
    SuiteRun(
        "federal-development",
        "agent_checks.federal_research_benchmark",
        118,
        ("--partition", "development"),
    ),
    SuiteRun(
        "federal-holdout-used",
        "agent_checks.federal_research_benchmark",
        32,
        ("--partition", "holdout"),
    ),
)


def run_broad_retrieval(
    output: Path,
    *,
    model: str,
    reasoning: str,
    timeout: int,
    workers: int,
) -> dict[str, Any]:
    """Run every maintained paired retrieval suite and seal one summary."""

    git = tracked_repository_identity()
    if git["tracked_worktree_clean"] is not True:
        raise ValueError("broad retrieval requires a clean tracked worktree")
    manifest = {
        "benchmark": BENCHMARK_VERSION,
        "model": model,
        "reasoning": reasoning,
        "timeout_seconds": timeout,
        "workers": workers,
        "question_total": sum(item.expected_questions for item in SUITES),
        "suites": [asdict(item) for item in SUITES],
        "git": git,
    }
    if output.exists():
        if _read_report(output / "manifest.json") != manifest:
            raise ValueError("existing broad retrieval manifest differs")
    else:
        output.mkdir(parents=True)
        _write_new_json(output / "manifest.json", manifest)

    reports: list[tuple[str, dict[str, Any]]] = []
    suite_runs: list[dict[str, Any]] = []
    for suite in SUITES:
        if tracked_repository_identity() != git:
            raise RuntimeError("tracked repository state changed during evaluation")
        report_path = output / f"{suite.name}.json"
        stdout_path = output / f"{suite.name}.stdout.txt"
        stderr_path = output / f"{suite.name}.stderr.txt"
        receipt_path = output / f"{suite.name}.run.json"
        if receipt_path.exists():
            receipt = _read_report(receipt_path)
            report = _read_report(report_path)
            _validate_suite_artifacts(
                suite,
                report,
                receipt,
                report_path=report_path,
                stdout_path=stdout_path,
                stderr_path=stderr_path,
            )
            reports.append((suite.name, report))
            suite_runs.append(receipt)
            continue
        _discard_unreceipted_suite_artifacts(
            receipt_path,
            report_path,
            stdout_path,
            stderr_path,
        )
        with tempfile.TemporaryDirectory(
            prefix=f".{suite.name}.",
            dir=output,
        ) as staging_name:
            staging = Path(staging_name)
            staged_report = staging / report_path.name
            staged_stdout = staging / stdout_path.name
            staged_stderr = staging / stderr_path.name
            staged_receipt = staging / receipt_path.name
            command = (
                sys.executable,
                "-m",
                suite.module,
                *suite.arguments,
                "--model",
                model,
                "--reasoning",
                reasoning,
                "--timeout",
                str(timeout),
                "--workers",
                str(workers),
                "--counterbalance-arms",
                "--output",
                str(staged_report),
            )
            started = time.monotonic()
            completed = subprocess.run(
                command,
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            wall_seconds = round(time.monotonic() - started, 3)
            _write_new_text(staged_stdout, completed.stdout)
            _write_new_text(staged_stderr, completed.stderr)
            if not staged_report.is_file():
                raise RuntimeError(
                    f"{suite.name} produced no report (exit {completed.returncode})"
                )
            report = _read_report(staged_report)
            if completed.returncode not in {0, 1, 2}:
                raise RuntimeError(
                    f"{suite.name} was incomplete (exit {completed.returncode})"
                )
            receipt = {
                "name": suite.name,
                "exit_code": completed.returncode,
                "completed": report.get("completed") is True,
                "wall_seconds": wall_seconds,
                "arm_order": "counterbalanced-within-pairs",
                "report": report_path.name,
                "report_sha256": _file_sha256(staged_report),
                "stdout_sha256": _file_sha256(staged_stdout),
                "stderr_sha256": _file_sha256(staged_stderr),
                "source_identities": {
                    key: report[key]
                    for key in (
                        "benchmark_id",
                        "evaluator",
                        "question_corpus",
                        "source_snapshot",
                        "oracle_sha256",
                    )
                    if key in report
                },
            }
            _validate_suite_artifacts(
                suite,
                report,
                receipt,
                report_path=staged_report,
                stdout_path=staged_stdout,
                stderr_path=staged_stderr,
            )
            _write_new_json(staged_receipt, receipt)
            os.replace(staged_report, report_path)
            os.replace(staged_stdout, stdout_path)
            os.replace(staged_stderr, stderr_path)
            os.replace(staged_receipt, receipt_path)
        reports.append((suite.name, report))
        suite_runs.append(receipt)

    if tracked_repository_identity() != git:
        raise RuntimeError("tracked repository state changed during evaluation")

    summary = aggregate_retrieval_reports(reports)
    if summary["overall"]["questions"] != manifest["question_total"]:
        raise ValueError("broad retrieval rows do not match the frozen question total")
    result = {
        "benchmark": BENCHMARK_VERSION,
        "evidence_role": (
            "secondary broad-coverage evidence; suite results are primary and "
            "the overall microaggregate is descriptive"
        ),
        "manifest_sha256": _file_sha256(output / "manifest.json"),
        "model": model,
        "reasoning": reasoning,
        "question_total": manifest["question_total"],
        "suite_runs": suite_runs,
        **summary,
    }
    if (output / "report.json").exists():
        if _read_report(output / "report.json") != result:
            raise ValueError("existing broad retrieval report differs")
    else:
        _write_new_json(output / "report.json", result)
    return result


def aggregate_retrieval_reports(
    reports: list[tuple[str, dict[str, Any]]],
) -> dict[str, Any]:
    """Aggregate scores, protocol compliance, volume, and paired latency."""

    suite_summaries: dict[str, Any] = {}
    all_rows: list[dict[str, Any]] = []
    for name, report in reports:
        rows = report.get("per_question")
        if not isinstance(rows, list):
            raise ValueError(f"{name} has no per-question results")
        suite_summaries[name] = _summarize_rows(rows)
        all_rows.extend({**row, "_suite": name} for row in rows)
    return {
        "completed": all(
            summary["completed_questions"] == summary["questions"]
            for summary in suite_summaries.values()
        ),
        "suites": suite_summaries,
        "overall": _summarize_rows(all_rows),
    }


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    _require_unique_case_ids(rows)
    clean_rows = [
        row
        for row in rows
        if row.get("completed") is True
        and _protocol_clean(row.get("mcp"), "mcp")
        and _protocol_clean(row.get("web"), "web")
    ]
    clean_by_arm = {
        arm: [
            row
            for row in rows
            if row.get("completed") is True and _protocol_clean(row.get(arm), arm)
        ]
        for arm in ("mcp", "web")
    }
    paired_score_rows = [
        row
        for row in clean_rows
        if all(
            _has_number(row, arm, key)
            for arm in ("mcp", "web")
            for key in ("common_score", "common_score_maximum")
        )
    ]
    paired_scores = {
        arm: tuple(int(row[arm]["common_score"]) for row in paired_score_rows)
        for arm in ("mcp", "web")
    }
    mcp_times = _numbers(clean_rows, "mcp", "elapsed_seconds")
    web_times = _numbers(clean_rows, "web", "elapsed_seconds")
    differences = tuple(
        float(row["mcp"]["elapsed_seconds"])
        - float(row["web"]["elapsed_seconds"])
        for row in clean_rows
        if _has_number(row, "mcp", "elapsed_seconds")
        and _has_number(row, "web", "elapsed_seconds")
    )
    return {
        "questions": len(rows),
        "completed_questions": sum(row.get("completed") is True for row in rows),
        "strict_retrieval_score": {
            arm: {
                "points": sum(
                    int(row.get(arm, {}).get("common_score", 0))
                    for row in clean_by_arm[arm]
                ),
                "maximum": sum(
                    int(row.get(arm, {}).get("common_score_maximum", 0))
                    for row in rows
                ),
            }
            for arm in ("mcp", "web")
        },
        "protocol_clean_retrieval_score": {
            arm: {
                "points": sum(
                    int(row.get(arm, {}).get("common_score", 0))
                    for row in clean_by_arm[arm]
                ),
                "maximum": sum(
                    int(row.get(arm, {}).get("common_score_maximum", 0))
                    for row in clean_by_arm[arm]
                ),
            }
            for arm in ("mcp", "web")
        },
        "paired_protocol_clean_retrieval_score": {
            arm: {
                "points": sum(paired_scores[arm]),
                "maximum": sum(
                    int(row[arm]["common_score_maximum"])
                    for row in paired_score_rows
                ),
            }
            for arm in ("mcp", "web")
        },
        "paired_protocol_clean_outcomes": {
            "samples": len(paired_score_rows),
            "mcp_higher": sum(
                row["mcp"]["common_score"] > row["web"]["common_score"]
                for row in paired_score_rows
            ),
            "web_higher": sum(
                row["web"]["common_score"] > row["mcp"]["common_score"]
                for row in paired_score_rows
            ),
            "ties": sum(
                row["mcp"]["common_score"] == row["web"]["common_score"]
                for row in paired_score_rows
            ),
        },
        "protocol_clean": {
            arm: sum(_protocol_clean(row.get(arm), arm) for row in rows)
            for arm in ("mcp", "web")
        },
        "latency_seconds": {
            "mcp": _number_summary(mcp_times),
            "web": _number_summary(web_times),
            "paired": {
                "samples": len(differences),
                "mcp_faster": sum(value < 0 for value in differences),
                "web_faster": sum(value > 0 for value in differences),
                "ties": sum(value == 0 for value in differences),
                "median_mcp_minus_web": (
                    round(median(differences), 3) if differences else None
                ),
            },
            "scope": "completed protocol-clean pairs only",
        },
        "latency_by_arm_order": {
            order: {
                "questions": len(selected),
                "mcp": _number_summary(_numbers(selected, "mcp", "elapsed_seconds")),
                "web": _number_summary(_numbers(selected, "web", "elapsed_seconds")),
            }
            for order, selected in _rows_by_arm_order(clean_rows).items()
        },
        "execution_volume": {
            arm: {
                key: int(sum(_numbers(rows, arm, "execution_audit", key)))
                for key in (
                    "event_log_bytes",
                    "tool_payload_bytes",
                    "response_bytes",
                )
            }
            for arm in ("mcp", "web")
        },
    }


def _require_unique_case_ids(rows: list[dict[str, Any]]) -> None:
    local_ids = [row.get("scenario_id") or row.get("case_id") for row in rows]
    if any(not isinstance(value, str) or not value for value in local_ids):
        raise ValueError("broad retrieval row has no case id")
    ids = [
        (row.get("_suite"), local_id)
        for row, local_id in zip(rows, local_ids, strict=True)
    ]
    if len(set(ids)) != len(ids):
        raise ValueError("broad retrieval repeats a case id")


def _rows_by_arm_order(
    rows: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        order = row.get("arm_order")
        label = f"{order[0]}-first" if isinstance(order, list) and order else "unrecorded"
        grouped.setdefault(label, []).append(row)
    return dict(sorted(grouped.items()))


def _protocol_clean(value: object, arm: str) -> bool:
    if not isinstance(value, dict):
        return False
    calls = value.get("tool_calls")
    failures = value.get("failed_tool_calls")
    if not isinstance(calls, list) or not isinstance(failures, list) or failures:
        return False
    if arm == "web":
        return bool(calls) and all(call == "web_search" for call in calls)
    allowed = set(PUBLIC_MCP_TOOL_NAMES)
    return bool(calls) and all(call in allowed for call in calls)


def _numbers(
    rows: list[dict[str, Any]],
    arm: str,
    *keys: str,
) -> tuple[float, ...]:
    values: list[float] = []
    for row in rows:
        value: object = row.get(arm)
        for key in keys:
            value = value.get(key) if isinstance(value, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            values.append(float(value))
    return tuple(values)


def _has_number(row: dict[str, Any], arm: str, key: str) -> bool:
    value = row.get(arm)
    return bool(
        isinstance(value, dict)
        and isinstance(value.get(key), (int, float))
        and not isinstance(value.get(key), bool)
    )


def _number_summary(values: tuple[float, ...]) -> dict[str, int | float | None]:
    return {
        "samples": len(values),
        "total": round(sum(values), 3) if values else None,
        "mean": round(mean(values), 3) if values else None,
        "median": round(median(values), 3) if values else None,
        "p90": round(_percentile(values, 0.9), 3) if values else None,
        "p95": round(_percentile(values, 0.95), 3) if values else None,
    }


def _percentile(values: tuple[float, ...], percentile: float) -> float:
    ordered = tuple(sorted(values))
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def _read_report(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"benchmark report is not an object: {path}")
    return value


def _validate_suite_artifacts(
    suite: SuiteRun,
    report: dict[str, Any],
    receipt: dict[str, Any],
    *,
    report_path: Path,
    stdout_path: Path,
    stderr_path: Path,
) -> None:
    rows = report.get("per_question")
    if not isinstance(rows, list) or len(rows) != suite.expected_questions:
        raise ValueError(
            f"{suite.name} per-question rows do not match the expected count"
        )
    _require_unique_case_ids(rows)
    observed = report.get("questions")
    if observed != suite.expected_questions:
        raise ValueError(
            f"{suite.name} question count changed: "
            f"expected {suite.expected_questions}, received {observed}"
        )
    completed = report.get("completed") is True
    if receipt.get("completed") is not completed:
        raise ValueError(f"{suite.name} receipt completion state differs")
    exit_code = receipt.get("exit_code")
    if (
        receipt.get("name") != suite.name
        or exit_code not in {0, 1, 2}
        or (completed and exit_code == 2)
        or (not completed and exit_code != 2)
    ):
        raise ValueError(f"{suite.name} run receipt is invalid")
    expected_hashes = {
        "report_sha256": _file_sha256(report_path),
        "stdout_sha256": _file_sha256(stdout_path),
        "stderr_sha256": _file_sha256(stderr_path),
    }
    if any(receipt.get(key) != value for key, value in expected_hashes.items()):
        raise ValueError(f"{suite.name} run artifact hash mismatch")


def _discard_unreceipted_suite_artifacts(
    receipt_path: Path,
    *artifact_paths: Path,
) -> None:
    if receipt_path.exists():
        return
    for path in artifact_paths:
        path.unlink(missing_ok=True)


def _file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _write_new_json(path: Path, value: object) -> None:
    encoded = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    _write_new_text(path, encoded)


def _write_new_text(path: Path, value: str) -> None:
    if path.exists():
        raise FileExistsError(path)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            raise FileExistsError(path)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default="gpt-5.6-sol")
    parser.add_argument("--reasoning", default="high")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    report = run_broad_retrieval(
        args.output,
        model=args.model,
        reasoning=args.reasoning,
        timeout=args.timeout,
        workers=args.workers,
    )
    return 0 if report["completed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
