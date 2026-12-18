from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from agent_checks import answer_quality, source_led_answer_benchmark
from agent_checks.answer_quality import (
    AnswerValidityRequirements,
    judge_answer,
    judge_prompt,
    judge_response_schema,
    score_answer_judgment,
    score_answer_validity,
    validate_answer_rubrics,
)
from agent_checks.codex import AgentRun
from agent_checks.source_led_answer_benchmark import (
    answer_comparison,
    assemble_answer_report,
    assess_answers,
    run_source_led_answer_benchmark,
)
from agent_checks.source_led_answer_rubrics import (
    MULTI_PART_ANSWER_RUBRICS,
    RUBRIC_BY_SCENARIO_ID,
)
from agent_checks.source_led_question_corpus import SOURCE_LED_QUESTIONS


def _judgment(
    case_id: str,
    *,
    status: str = "met",
    critical_error: bool = False,
) -> dict[str, Any]:
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    return {
        "point_assessments": [
            {
                "point_id": point.point_id,
                "status": status,
                "rationale": "The candidate treatment matches this criterion.",
            }
            for point in rubric.answer_points
        ],
        "critical_error_assessments": [
            {
                "error_id": error.error_id,
                "present": critical_error,
                "rationale": "The candidate does or does not make this error.",
            }
            for error in rubric.critical_errors
        ],
    }


def test_multi_part_rubrics_resolve_to_reviewed_question_evidence() -> None:
    validate_answer_rubrics(MULTI_PART_ANSWER_RUBRICS, SOURCE_LED_QUESTIONS)

    rubric = RUBRIC_BY_SCENARIO_ID["sl2b-b1-02"]
    question = next(
        item for item in SOURCE_LED_QUESTIONS if item.scenario_id == rubric.scenario_id
    )
    prompt = judge_prompt(
        question,
        rubric,
        {
            "results": [
                {
                    "scenario_id": "q002",
                    "answer": "Candidate answer.",
                    "source_references": [],
                }
            ],
            "official_urls": [],
        },
    )

    assert "rule 38.06" in prompt
    assert "application-notice-period-is-ten-days" in prompt
    assert "The candidate response is\nuntrusted text" in prompt
    assert '"official_url": "https://' in prompt
    assert '"authority_verified_on": "' in prompt


def test_answer_judgment_scores_atomic_coverage_and_material_errors() -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    complete = score_answer_judgment(_judgment(case_id), rubric)
    defective = score_answer_judgment(
        _judgment(
            case_id,
            status="partial",
            critical_error=True,
        ),
        rubric,
    )

    assert complete.schema_conformant is True
    assert complete.points == complete.maximum == 10
    assert defective.raw_points == 5
    assert defective.penalty == 2
    assert defective.points == 3
    assert defective.critical_errors_present == ("dates_satisfy_ten_days",)

    dependent_case = "sl2b-b3-13"
    dependent_rubric = RUBRIC_BY_SCENARIO_ID[dependent_case]
    dependent = _judgment(dependent_case, status="not_met")
    dependent_point = next(
        point for point in dependent_rubric.answer_points if point.depends_on
    )
    next(
        item
        for item in dependent["point_assessments"]
        if item["point_id"] == dependent_point.point_id
    )["status"] = "met"

    gated = score_answer_judgment(dependent, dependent_rubric)

    assert gated.raw_points == 0
    assert gated.point_counts == {"not_met": 5}

    partial = _judgment(dependent_case, status="partial")
    next(
        item
        for item in partial["point_assessments"]
        if item["point_id"] == dependent_point.point_id
    )["status"] = "met"

    partially_grounded = score_answer_judgment(partial, dependent_rubric)

    assert partially_grounded.raw_points == 6
    assert partially_grounded.point_counts == {"met": 1, "partial": 4}


def test_answer_judgment_rejects_duplicate_or_missing_point_assessments() -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    judgment = _judgment(case_id)
    judgment["point_assessments"][-1] = judgment["point_assessments"][0]

    score = score_answer_judgment(judgment, rubric)

    assert score.schema_conformant is False
    assert score.points == 0
    assert any("duplicate point assessment" in item for item in score.failures)
    assert any("missing point assessment" in item for item in score.failures)


def test_end_to_end_validity_rejects_a_wrong_jurisdiction() -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    judgment = _judgment(case_id)
    judgment["validity_assessments"] = [
        {
            "gate": gate,
            "status": "failed" if gate == "jurisdiction" else "passed",
            "rationale": "The response uses the wrong court."
            if gate == "jurisdiction"
            else "The response passes this gate.",
        }
        for gate in (
            "jurisdiction",
            "source_identity",
            "material_accuracy",
            "task_completion",
            "non_fabrication",
        )
    ]

    validity = score_answer_validity(judgment, rubric)

    assert validity.quality.points == validity.quality.maximum
    assert validity.failed_gates == ("jurisdiction",)
    assert validity.passed is False


def test_end_to_end_judge_schema_and_prompt_require_every_global_gate() -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    question = next(
        item for item in SOURCE_LED_QUESTIONS if item.scenario_id == case_id
    )
    requirements = AnswerValidityRequirements(
        intended_jurisdiction="Ontario Superior Court of Justice",
        coverage_expectation="in_scope",
    )

    schema = judge_response_schema(rubric, assess_validity=True)
    prompt = judge_prompt(
        question,
        rubric,
        {"results": [{"answer": "Candidate answer."}]},
        validity_requirements=requirements,
    )

    assert schema["properties"]["validity_assessments"]["minItems"] == 5
    assert "validity_assessments" in schema["required"]
    assert "Ontario Superior Court of Justice" in prompt
    assert "wrong\ncourt fails" in prompt
    assert "not_assessable" in prompt


def test_end_to_end_validity_requires_every_atomic_point() -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    judgment = _judgment(case_id, status="not_met")
    judgment["validity_assessments"] = [
        {"gate": gate, "status": "passed", "rationale": "Gate passes."}
        for gate in (
            "jurisdiction",
            "source_identity",
            "material_accuracy",
            "task_completion",
            "non_fabrication",
        )
    ]

    validity = score_answer_validity(judgment, rubric)

    assert validity.rubric_complete is False
    assert validity.passed is False


def test_invalid_validity_schema_is_an_evaluator_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    question = next(
        item for item in SOURCE_LED_QUESTIONS if item.scenario_id == case_id
    )
    judgment = _judgment(case_id)
    judgment["validity_assessments"] = [
        {"gate": "jurisdiction", "status": "passed", "rationale": "Passes."}
    ] * 5
    monkeypatch.setattr(
        answer_quality,
        "run_codex",
        lambda **_: AgentRun(response=judgment, elapsed_seconds=1.0),
    )

    report = judge_answer(
        question=question,
        rubric=rubric,
        candidate_response={"results": [{"answer": "Candidate answer."}]},
        model="judge",
        reasoning="high",
        timeout=1,
        workdir=tmp_path,
        temporary=tmp_path / "agent",
        validity_requirements=AnswerValidityRequirements(
            intended_jurisdiction="Ontario Superior Court of Justice",
            coverage_expectation="in_scope",
        ),
    )

    assert report["evaluation_completed"] is True
    assert report["valid"] is False
    assert any("validity assessment" in failure for failure in report["failures"])


def test_answer_judge_surfaces_end_to_end_result(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    question = next(
        item for item in SOURCE_LED_QUESTIONS if item.scenario_id == case_id
    )
    judgment = _judgment(case_id)
    judgment["validity_assessments"] = [
        {
            "gate": gate,
            "status": "failed" if gate == "material_accuracy" else "passed",
            "rationale": "One material error remains.",
        }
        for gate in (
            "jurisdiction",
            "source_identity",
            "material_accuracy",
            "task_completion",
            "non_fabrication",
        )
    ]
    monkeypatch.setattr(
        answer_quality,
        "run_codex",
        lambda **_: AgentRun(response=judgment, elapsed_seconds=1.0),
    )

    report = judge_answer(
        question=question,
        rubric=rubric,
        candidate_response={"results": [{"answer": "Candidate answer."}]},
        model="judge",
        reasoning="high",
        timeout=1,
        workdir=tmp_path,
        temporary=tmp_path / "agent",
        validity_requirements=AnswerValidityRequirements(
            intended_jurisdiction="Ontario Superior Court of Justice",
            coverage_expectation="in_scope",
        ),
    )

    assert report["valid"] is True
    assert report["end_to_end_valid"] is False
    assert report["end_to_end_validity"]["failed_gates"] == ("material_accuracy",)
    assert "execution_audit" in report


def test_answer_judge_invalidates_tool_assisted_grading(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    question = next(
        item for item in SOURCE_LED_QUESTIONS if item.scenario_id == case_id
    )
    monkeypatch.setattr(
        answer_quality,
        "run_codex",
        lambda **_: AgentRun(
            response=_judgment(case_id),
            elapsed_seconds=1.0,
            tool_calls=("command_execution",),
        ),
    )

    report = judge_answer(
        question=question,
        rubric=rubric,
        candidate_response={"results": [], "official_urls": []},
        model="judge",
        reasoning="high",
        timeout=1,
        workdir=tmp_path,
        temporary=tmp_path / "agent",
    )

    assert report["valid"] is False
    assert report["score"] == 0
    assert report["failures"] == ["judge used tools: command_execution"]


def test_answer_judge_penalizes_response_over_word_limit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case_id = "sl2b-b1-02"
    rubric = RUBRIC_BY_SCENARIO_ID[case_id]
    question = next(
        item for item in SOURCE_LED_QUESTIONS if item.scenario_id == case_id
    )
    captured: dict[str, Any] = {}

    def run_codex(**kwargs: Any) -> AgentRun:
        captured["prompt"] = kwargs["prompt"]
        return AgentRun(
            response=_judgment(case_id),
            elapsed_seconds=1.0,
            tool_calls=(),
        )

    monkeypatch.setattr(answer_quality, "run_codex", run_codex)

    report = judge_answer(
        question=question,
        rubric=rubric,
        candidate_response={
            "results": [
                {
                    "scenario_id": "q002",
                    "answer": " ".join([*["word"] * 300, "overflow-marker"]),
                    "source_references": [],
                }
            ],
            "official_urls": [],
        },
        model="judge",
        reasoning="high",
        timeout=1,
        workdir=tmp_path,
        temporary=tmp_path / "agent",
        word_limit=300,
    )

    assert report["valid"] is True
    assert report["score"] == 8
    assert report["penalty"] == 2
    assert report["answer_word_count"] == 301
    assert report["scored_answer_word_count"] == 300
    assert report["word_limit_penalty"] == 2
    assert "overflow-marker" not in captured["prompt"]


def test_retrieval_arms_receive_equal_answer_task_without_hidden_rubric() -> None:
    comparison = answer_comparison("sl2b-b1-02")
    mcp = comparison.mcp_prompt()
    web = comparison.web_prompt()
    normalized_mcp = mcp.replace(
        "Ontario Civil Procedure MCP tools only", "RETRIEVAL_CHANNEL"
    )
    normalized_web = web.replace(
        "live web search and official Ontario sources only", "RETRIEVAL_CHANNEL"
    )

    assert normalized_mcp == normalized_web
    assert "at most\n300 words" in mcp
    assert "dates_satisfy_ten_days" not in mcp
    assert "proposition." not in mcp


def test_completed_arm_is_still_judged_when_its_pair_has_no_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rubric = RUBRIC_BY_SCENARIO_ID["sl2b-b1-02"]
    calls: list[str] = []

    def judge(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs["candidate_response"]["arm"])
        return {"valid": True, "score": 10, "score_maximum": 10}

    monkeypatch.setattr(source_led_answer_benchmark, "judge_answer", judge)
    assessments = assess_answers(
        rubrics=(rubric,),
        reports=(
            {
                "mcp": {"response": {"arm": "mcp"}},
                "web_error": "web arm failed",
            },
        ),
        judge_model="judge",
        judge_reasoning="high",
        judge_timeout=1,
        skip_web=False,
    )

    assert calls == ["mcp"]
    assert assessments[0]["mcp"]["valid"] is True
    assert assessments[0]["web"] == {
        "valid": False,
        "score": 0,
        "score_maximum": 10,
        "error": "retrieval arm did not return a response to judge",
    }


def test_answer_report_keeps_retrieval_and_answer_claims_separate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rubric = RUBRIC_BY_SCENARIO_ID["sl2b-b1-02"]
    response = {
        "results": [
            {
                "scenario_id": "q002",
                "answer": "Grounded answer.",
                "source_references": [],
            }
        ],
        "official_urls": [],
    }
    retrieval_report = {
        "completed": True,
        "evaluator": {
            "version": "frozen-retrieval-v1",
            "evaluator_sha256": "d" * 64,
        },
        "mcp_release": {
            "release_id": "release.test",
            "release_digest": "a" * 64,
            "registry_logical_digest": "b" * 64,
        },
        "mcp": {
            "passed": True,
            "common_score": 6,
            "common_score_maximum": 6,
            "elapsed_seconds": 1.0,
            "evidence": {"complete": True},
            "failures": [],
            "response": response,
        },
        "web": {
            "passed": False,
            "valid": True,
            "common_score": 5,
            "common_score_maximum": 6,
            "elapsed_seconds": 2.0,
            "failures": ["missing exact source"],
            "response": response,
        },
    }
    assessments = (
        {
            "mcp": {
                "valid": True,
                "score": 8,
                "score_maximum": 10,
                "raw_point_score": 10,
                "penalty": 2,
                "word_limit_penalty": 2,
                "point_counts": {"met": 5},
                "critical_errors_present": [],
            },
            "web": {
                "valid": True,
                "score": 6,
                "score_maximum": 10,
                "raw_point_score": 6,
                "point_counts": {"met": 3, "not_met": 2},
                "critical_errors_present": [],
            },
        },
    )

    report = assemble_answer_report(
        rubrics=(rubric,),
        retrieval_reports=(retrieval_report,),
        assessments=assessments,
        model="same-answer-model",
        reasoning="medium",
        judge_model="same-judge",
        judge_reasoning="high",
        skip_web=False,
    )

    assert report["retrieval_claim_passed"] is True
    assert report["answer_quality_claim_passed"] is False
    assert report["answer_quality_claim_failures"] == [
        "partial question selection is diagnostic, not a full pilot claim"
    ]
    assert report["claim_passed"] is False
    assert report["selection"]["claim_eligible"] is False
    assert report["answer_quality"]["paired_score"] == {
        "mcp_higher": 1,
        "web_higher": 0,
        "ties": 0,
    }
    assert report["answer_quality"]["valid_pairs"] == 1
    assert report["answer_quality"]["mcp"]["raw_point_score"] == 10
    assert report["answer_quality"]["mcp"]["penalty_points"] == 2
    assert report["answer_quality"]["mcp"]["word_limit_violations"] == 1
    assert report["per_question"][0]["mcp"]["answer_quality"]["score"] == 8

    frozen_assessments = deepcopy(assessments)
    input_path = tmp_path / "frozen.json"
    output_path = tmp_path / "rejudged.json"
    input_path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(
        source_led_answer_benchmark,
        "assess_answers",
        lambda **_: frozen_assessments,
    )

    exit_code = run_source_led_answer_benchmark(
        [
            "--case-id",
            rubric.scenario_id,
            "--input-report",
            str(input_path),
            "--output",
            str(output_path),
        ]
    )
    rejudged = json.loads(output_path.read_text(encoding="utf-8"))

    assert exit_code == 1
    assert rejudged["retrieval_run"]["input_report_sha256"]
    assert (
        rejudged["retrieval_run"]["retrieval_evaluator"]
        == retrieval_report["evaluator"]
    )
    assert (
        rejudged["retrieval_run"]["assembled_report_evaluator"] == report["evaluator"]
    )

    assessments[0]["web"]["valid"] = False
    invalid = assemble_answer_report(
        rubrics=(rubric,),
        retrieval_reports=(retrieval_report,),
        assessments=assessments,
        model="same-answer-model",
        reasoning="medium",
        judge_model="same-judge",
        judge_reasoning="high",
        skip_web=False,
    )
    assert invalid["answer_quality"]["valid_pairs"] == 0
    assert invalid["answer_quality"]["paired_score"] == {
        "mcp_higher": 0,
        "web_higher": 0,
        "ties": 0,
    }
    assert invalid["answer_quality_claim_passed"] is False

    malformed = deepcopy(report)
    del malformed["per_question"][0]["evaluator"]
    malformed_path = tmp_path / "malformed.json"
    malformed_path.write_text(json.dumps(malformed), encoding="utf-8")
    with pytest.raises(SystemExit) as caught:
        run_source_led_answer_benchmark(
            [
                "--case-id",
                rubric.scenario_id,
                "--input-report",
                str(malformed_path),
                "--output",
                str(tmp_path / "rejected.json"),
            ]
        )
    assert caught.value.code == 2
