from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import pytest

from agent_checks.preliminary_retrieval import (
    SuiteRun,
    _discard_unreceipted_suite_artifacts,
    _validate_suite_artifacts,
    aggregate_retrieval_reports,
)


def _arm(score: int, elapsed: float, tool: str, payload: int) -> dict[str, object]:
    return {
        "common_score": score,
        "common_score_maximum": 4,
        "elapsed_seconds": elapsed,
        "tool_calls": [tool],
        "failed_tool_calls": [],
        "execution_audit": {
            "event_log_bytes": payload * 2,
            "tool_payload_bytes": payload,
            "response_bytes": 100,
        },
    }


def test_broad_retrieval_summary_keeps_speed_protocol_and_suites_visible() -> None:
    rows = [
        {
            "scenario_id": "q1",
            "completed": True,
            "arm_order": ["mcp", "web"],
            "mcp": _arm(4, 2.0, "ontario.search_palace", 20),
            "web": _arm(2, 4.0, "web_search", 10),
        },
        {
            "scenario_id": "q2",
            "completed": True,
            "arm_order": ["web", "mcp"],
            "mcp": _arm(2, 6.0, "ontario.get_authority", 30),
            "web": _arm(4, 5.0, "web_search", 15),
        },
    ]

    report = aggregate_retrieval_reports([("synthetic", {"per_question": rows})])

    assert report["completed"] is True
    assert report["overall"]["questions"] == 2
    assert report["overall"]["strict_retrieval_score"] == {
        "mcp": {"points": 6, "maximum": 8},
        "web": {"points": 6, "maximum": 8},
    }
    assert report["overall"]["paired_protocol_clean_retrieval_score"] == {
        "mcp": {"points": 6, "maximum": 8},
        "web": {"points": 6, "maximum": 8},
    }
    assert report["overall"]["paired_protocol_clean_outcomes"] == {
        "samples": 2,
        "mcp_higher": 1,
        "web_higher": 1,
        "ties": 0,
    }
    assert report["overall"]["protocol_clean"] == {"mcp": 2, "web": 2}
    assert report["overall"]["latency_seconds"]["mcp"] == {
        "samples": 2,
        "total": 8.0,
        "mean": 4.0,
        "median": 4.0,
        "p90": 5.6,
        "p95": 5.8,
    }
    assert report["overall"]["latency_seconds"]["paired"] == {
        "samples": 2,
        "mcp_faster": 1,
        "web_faster": 1,
        "ties": 0,
        "median_mcp_minus_web": -0.5,
    }
    assert report["overall"]["execution_volume"]["mcp"] == {
        "event_log_bytes": 100,
        "tool_payload_bytes": 50,
        "response_bytes": 200,
    }


def test_broad_retrieval_namespaces_case_ids_by_suite() -> None:
    row = {
        "scenario_id": "q1",
        "completed": True,
        "arm_order": ["mcp", "web"],
        "mcp": _arm(4, 2.0, "ontario.search_palace", 20),
        "web": _arm(2, 4.0, "web_search", 10),
    }

    report = aggregate_retrieval_reports(
        [
            ("civil", {"per_question": [row]}),
            ("family", {"per_question": [row]}),
        ]
    )

    assert report["overall"]["questions"] == 2
    assert report["overall"]["completed_questions"] == 2


def test_broad_retrieval_summary_rejects_unexpected_or_failed_tools() -> None:
    mcp = _arm(4, 1.0, "command_execution", 1)
    web = _arm(4, 1.0, "web_search", 1)
    web["failed_tool_calls"] = ["web_search"]
    rows = [
        {
            "scenario_id": "q1",
            "completed": True,
            "arm_order": ["mcp", "web"],
            "mcp": mcp,
            "web": web,
        }
    ]

    report = aggregate_retrieval_reports([("synthetic", {"per_question": rows})])

    assert report["overall"]["protocol_clean"] == {"mcp": 0, "web": 0}
    assert report["overall"]["strict_retrieval_score"] == {
        "mcp": {"points": 0, "maximum": 4},
        "web": {"points": 0, "maximum": 4},
    }
    assert report["overall"]["protocol_clean_retrieval_score"] == {
        "mcp": {"points": 0, "maximum": 0},
        "web": {"points": 0, "maximum": 0},
    }
    assert report["overall"]["paired_protocol_clean_outcomes"]["samples"] == 0
    assert report["overall"]["latency_seconds"]["paired"]["samples"] == 0


def test_strict_score_only_zeroes_the_arm_that_broke_protocol() -> None:
    mcp = _arm(4, 1.0, "command_execution", 1)
    web = _arm(3, 2.0, "web_search", 1)

    report = aggregate_retrieval_reports(
        [
            (
                "synthetic",
                {
                    "per_question": [
                        {
                            "scenario_id": "q1",
                            "completed": True,
                            "arm_order": ["mcp", "web"],
                            "mcp": mcp,
                            "web": web,
                        }
                    ]
                },
            )
        ]
    )

    assert report["overall"]["strict_retrieval_score"] == {
        "mcp": {"points": 0, "maximum": 4},
        "web": {"points": 3, "maximum": 4},
    }
    assert report["overall"]["protocol_clean_retrieval_score"] == {
        "mcp": {"points": 0, "maximum": 0},
        "web": {"points": 3, "maximum": 4},
    }


def test_suite_receipt_cannot_claim_more_questions_than_it_contains(
    tmp_path: Path,
) -> None:
    suite = SuiteRun("synthetic", "agent_checks.synthetic", 2)

    with pytest.raises(ValueError, match="per-question rows"):
        _validate_suite_artifacts(
            suite,
            {"questions": 2, "completed": True, "per_question": []},
            {"name": "synthetic", "exit_code": 0},
            report_path=tmp_path / "report.json",
            stdout_path=tmp_path / "stdout.txt",
            stderr_path=tmp_path / "stderr.txt",
        )


def test_unreceipted_suite_artifacts_are_discarded_for_resume(
    tmp_path: Path,
) -> None:
    receipt = tmp_path / "suite.run.json"
    artifacts = [
        tmp_path / "suite.json",
        tmp_path / "suite.stdout.txt",
        tmp_path / "suite.stderr.txt",
    ]
    for path in artifacts:
        path.write_text("partial", encoding="utf-8")

    _discard_unreceipted_suite_artifacts(receipt, *artifacts)

    assert not any(path.exists() for path in artifacts)


def test_terminal_generation_failure_is_retained_as_evidence(
    tmp_path: Path,
) -> None:
    suite = SuiteRun("synthetic", "agent_checks.synthetic", 1)
    report_path = tmp_path / "suite.json"
    stdout_path = tmp_path / "suite.stdout.txt"
    stderr_path = tmp_path / "suite.stderr.txt"
    report_path.write_text("{}", encoding="utf-8")
    stdout_path.write_text("", encoding="utf-8")
    stderr_path.write_text("one arm timed out", encoding="utf-8")
    report = {
        "questions": 1,
        "completed": False,
        "per_question": [{"scenario_id": "q1", "completed": False}],
    }
    receipt = {
        "name": "synthetic",
        "exit_code": 2,
        "completed": False,
        "report_sha256": sha256(report_path.read_bytes()).hexdigest(),
        "stdout_sha256": sha256(stdout_path.read_bytes()).hexdigest(),
        "stderr_sha256": sha256(stderr_path.read_bytes()).hexdigest(),
    }

    _validate_suite_artifacts(
        suite,
        report,
        receipt,
        report_path=report_path,
        stdout_path=stdout_path,
        stderr_path=stderr_path,
    )
