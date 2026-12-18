from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from typing import Any

from .answer_quality import (
    judge_answer,
    rubric_digest,
    validate_answer_rubrics,
)
from .evaluator_identity import evaluator_digest, retrieval_source_digest
from .mcp_web_comparison import (
    McpWebComparison,
    accepted_source_snapshot,
    comparison_reports,
)
from .operational_research_benchmark import (
    assemble_operational_comparison_report,
)
from .source_evaluation import URL_IDENTITY_MAP_SHA256
from .source_led_answer_rubrics import (
    MULTI_PART_ANSWER_RUBRICS,
    MULTI_PART_RUBRIC_VERSION,
    RUBRIC_BY_SCENARIO_ID,
    AnswerRubric,
    MultiPartKind,
)
from .source_led_question_corpus import (
    SOURCE_LED_CORPUS_VERSION,
    SOURCE_LED_QUESTIONS,
)
from .source_led_research_benchmark import (
    source_led_comparison,
    source_led_questions,
)

ROOT = Path(__file__).parents[1]
SOURCE_LED_ANSWER_BENCHMARK_VERSION = "source-led-answer-v1.11"
ANSWER_WORD_LIMIT = 300
ANSWER_CHARACTER_LIMIT = 5000
_QUESTION_BY_ID = {question.scenario_id: question for question in SOURCE_LED_QUESTIONS}
_KINDS: tuple[MultiPartKind, ...] = (
    "same_source_multi_aspect",
    "cross_source_synthesis",
    "dependent_multi_step",
    "fact_sensitive",
)
_EVALUATOR_FILES = (
    "answer_quality.py",
    "benchmark_scoring.py",
    "mcp_web_comparison.py",
    "operational_research_benchmark.py",
    "reporting.py",
    "reviewed_retrieval_suite.py",
    "source_evaluation.py",
    "source_led_answer_benchmark.py",
    "source_led_answer_rubrics.py",
    "source_led_question_corpus.py",
    "source_led_research_benchmark.py",
    "source_snapshots.py",
)


def answer_evaluator_metadata() -> dict[str, str]:
    return {
        "version": SOURCE_LED_ANSWER_BENCHMARK_VERSION,
        "evaluator_sha256": evaluator_digest(
            SOURCE_LED_ANSWER_BENCHMARK_VERSION,
            agent_files=_EVALUATOR_FILES,
            policy={
                "answer_word_limit": ANSWER_WORD_LIMIT,
                "point_scores": {
                    "met": 2,
                    "partial": 1,
                    "not_met": 0,
                    "contradicted": 0,
                },
                "critical_error_penalty": 2,
                "word_limit_penalty": 2,
                "over_limit_scoring": "first_300_words",
                "judge_point_scoring": "independent",
                "dependency_scoring": "missing_prerequisite_gate",
                "judge_tools_allowed": False,
            },
        ),
        "retrieval_source_sha256": retrieval_source_digest(),
        "question_corpus": SOURCE_LED_CORPUS_VERSION,
        "answer_rubrics": MULTI_PART_RUBRIC_VERSION,
        "answer_rubrics_sha256": rubric_digest(MULTI_PART_ANSWER_RUBRICS),
        "url_identity_map_sha256": URL_IDENTITY_MAP_SHA256,
    }


def answer_comparison(case_id: str) -> McpWebComparison:
    rubric = RUBRIC_BY_SCENARIO_ID.get(case_id)
    if rubric is None:
        raise ValueError(f"unknown multi-part answer question: {case_id}")
    runtime_question = source_led_questions((case_id,))[0]
    base = source_led_comparison(case_id)
    schema = deepcopy(base.response_schema)
    schema["properties"]["results"]["items"]["properties"]["answer"] = {
        "type": "string",
        "minLength": 1,
        "maxLength": ANSWER_CHARACTER_LIMIT,
    }
    return replace(
        base,
        benchmark_id=f"{SOURCE_LED_ANSWER_BENCHMARK_VERSION}-{case_id}",
        description=(
            "Compare source retrieval and multi-part answer quality using MCP and "
            "live official-web search."
        ),
        scope=(
            "Both retrieval arms receive the same natural question, answer "
            "instructions, model, reasoning effort, and structured schema. Only "
            "retrieval access differs. Retrieval is scored against reviewed "
            "minimum sources; after both arms finish, a separate source-bound "
            "judge assesses each answer independently against the same hidden "
            "atomic rubric."
        ),
        temporary_prefix="ontario-source-led-answer-v1-",
        response_schema=schema,
        mcp_prompt=lambda: _answer_prompt(
            runtime_question.scenario_id,
            runtime_question.question,
            "Ontario Civil Procedure MCP tools only",
        ),
        web_prompt=lambda: _answer_prompt(
            runtime_question.scenario_id,
            runtime_question.question,
            "live web search and official Ontario sources only",
        ),
        oracle_sha256=_answer_oracle_sha256(base, rubric),
        evaluator=answer_evaluator_metadata(),
    )


def _answer_prompt(scenario_id: str, question: str, retrieval: str) -> str:
    return f"""\
Use {retrieval}. Do not inspect local repository files or use another retrieval
channel.

QUESTION: {question}

Return one result with scenario_id `{scenario_id}`. Answer in at most
{ANSWER_WORD_LIMIT} words. Address every distinct issue raised by the facts,
connect the governing requirements to those facts, and state when a conclusion
depends on a missing fact or court discretion. Use exact rule or statutory
pinpoints in the answer for material legal propositions.

In `source_references`, cite every official source needed to address each
distinct requirement in the question, and no others. Use a source title allowed
by the schema and the exact numbered provision or official page heading. In
`official_urls`, include the direct current official page for every source used.
Return only the requested JSON.
"""


def _answer_oracle_sha256(
    base: McpWebComparison,
    rubric: AnswerRubric,
) -> str:
    return sha256(
        json.dumps(
            {
                "retrieval_oracle_sha256": base.oracle_sha256,
                "answer_rubric": asdict(rubric),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def assess_answers(
    *,
    rubrics: tuple[AnswerRubric, ...],
    reports: tuple[dict[str, Any], ...],
    judge_model: str,
    judge_reasoning: str,
    judge_timeout: int,
    skip_web: bool,
) -> tuple[dict[str, Any], ...]:
    if len(rubrics) != len(reports):
        raise ValueError("one retrieval report is required per answer rubric")
    with tempfile.TemporaryDirectory(prefix="ontario-answer-judge-") as name:
        temporary = Path(name)
        assessments: list[dict[str, Any]] = []
        for index, (rubric, report) in enumerate(
            zip(rubrics, reports, strict=True), start=1
        ):
            question = _QUESTION_BY_ID[rubric.scenario_id]
            item: dict[str, Any] = {}
            arms = ("mcp",) if skip_web else ("mcp", "web")
            for arm_index, arm in enumerate(arms, start=1):
                arm_report = report.get(arm)
                response = (
                    arm_report.get("response")
                    if isinstance(arm_report, dict)
                    else None
                )
                if not isinstance(response, dict):
                    item[arm] = {
                        "valid": False,
                        "score": 0,
                        "score_maximum": len(rubric.answer_points) * 2,
                        "error": "retrieval arm did not return a response to judge",
                    }
                    continue
                workdir = temporary / f"question-{index}" / f"candidate-{arm_index}"
                workdir.mkdir(parents=True)
                item[arm] = judge_answer(
                    question=question,
                    rubric=rubric,
                    candidate_response=response,
                    model=judge_model,
                    reasoning=judge_reasoning,
                    timeout=judge_timeout,
                    workdir=workdir,
                    temporary=workdir / "agent",
                    word_limit=ANSWER_WORD_LIMIT,
                )
            assessments.append(item)
    return tuple(assessments)


def assemble_answer_report(
    *,
    rubrics: tuple[AnswerRubric, ...],
    retrieval_reports: tuple[dict[str, Any], ...],
    assessments: tuple[dict[str, Any], ...],
    model: str,
    reasoning: str,
    judge_model: str,
    judge_reasoning: str,
    skip_web: bool,
    source_snapshot: dict[str, Any] | None = None,
    retrieval_run: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if len(rubrics) != len(retrieval_reports) or len(rubrics) != len(assessments):
        raise ValueError("rubrics, retrieval reports, and assessments must align")
    comparisons = tuple(answer_comparison(rubric.scenario_id) for rubric in rubrics)
    runtime_questions = tuple(
        source_led_questions((rubric.scenario_id,))[0] for rubric in rubrics
    )
    metadata = {
        runtime.scenario_id: {
            "case_id": rubric.scenario_id,
            "multi_part_kind": rubric.kind,
            "answer_points": len(rubric.answer_points),
            "critical_errors": len(rubric.critical_errors),
        }
        for runtime, rubric in zip(runtime_questions, rubrics, strict=True)
    }
    report = assemble_operational_comparison_report(
        questions=runtime_questions,
        reports=retrieval_reports,
        model=model,
        reasoning=reasoning,
        skip_web=skip_web,
        benchmark_version=SOURCE_LED_ANSWER_BENCHMARK_VERSION,
        question_corpus=SOURCE_LED_CORPUS_VERSION,
        evaluator=answer_evaluator_metadata(),
        source_snapshot=(
            accepted_source_snapshot(comparisons[0])
            if source_snapshot is None
            else source_snapshot
        ),
        question_metadata=metadata,
    )
    retrieval_completed = bool(report["completed"])
    retrieval_claim_passed = bool(report.get("claim_passed"))
    retrieval_claim_failures = list(report.get("claim_failures", ()))
    for item, assessment in zip(
        report["per_question"], assessments, strict=True
    ):
        for arm in ("mcp", "web"):
            if arm in assessment and isinstance(item.get(arm), dict):
                item[arm]["answer_quality"] = assessment[arm]

    summary, answer_failures = _answer_summary(assessments, skip_web=skip_web)
    full_pilot = rubrics == MULTI_PART_ANSWER_RUBRICS
    if not full_pilot:
        answer_failures.insert(
            0,
            "partial question selection is diagnostic, not a full pilot claim",
        )
    answer_completed = summary["all_judgments_valid"]
    report["retrieval_completed"] = retrieval_completed
    report["answer_evaluation_completed"] = answer_completed
    report["completed"] = retrieval_completed and answer_completed
    report["retrieval_claim_passed"] = retrieval_claim_passed
    report["retrieval_claim_failures"] = retrieval_claim_failures
    report["answer_quality"] = {
        "rubric_version": MULTI_PART_RUBRIC_VERSION,
        "rubric_sha256": rubric_digest(rubrics),
        "judge": {"model": judge_model, "reasoning": judge_reasoning},
        **summary,
    }
    report["selection"] = {
        "multi_part_kinds": dict(
            sorted(Counter(rubric.kind for rubric in rubrics).items())
        ),
        "answer_points": sum(len(rubric.answer_points) for rubric in rubrics),
        "claim_eligible": full_pilot,
    }
    if retrieval_run is not None:
        report["retrieval_run"] = retrieval_run
    if skip_web:
        report["claim_passed"] = False
        report["claim_failures"] = [
            "MCP-only diagnostic cannot establish a comparative answer claim"
        ]
        report["diagnostic_passed"] = bool(
            report.get("diagnostic_passed") and answer_completed
        )
    else:
        report["answer_quality_claim_passed"] = not answer_failures
        report["answer_quality_claim_failures"] = answer_failures
        report["claim_passed"] = retrieval_claim_passed and not answer_failures
        report["claim_failures"] = [
            *(f"retrieval: {failure}" for failure in retrieval_claim_failures),
            *(f"answer quality: {failure}" for failure in answer_failures),
        ]
    return report


def _answer_summary(
    assessments: tuple[dict[str, Any], ...],
    *,
    skip_web: bool,
) -> tuple[dict[str, Any], list[str]]:
    arms = ("mcp",) if skip_web else ("mcp", "web")
    arm_summaries: dict[str, dict[str, Any]] = {}
    all_valid = True
    for arm in arms:
        values = [item.get(arm) for item in assessments]
        valid = [value for value in values if isinstance(value, dict)]
        valid_count = sum(value.get("valid") is True for value in valid)
        all_valid = all_valid and valid_count == len(assessments)
        score = sum(
            int(value.get("score", 0))
            for value in valid
            if value.get("valid") is True
        )
        maximum = sum(int(value.get("score_maximum", 0)) for value in valid)
        point_counts = Counter(
            {
                status: sum(
                    int(value.get("point_counts", {}).get(status, 0))
                    for value in valid
                    if isinstance(value.get("point_counts"), dict)
                )
                for status in ("met", "partial", "not_met", "contradicted")
            }
        )
        arm_summaries[arm] = {
            "valid_judgments": valid_count,
            "raw_point_score": sum(
                int(value.get("raw_point_score", 0))
                for value in valid
                if value.get("valid") is True
            ),
            "score": score,
            "score_maximum": maximum,
            "score_rate": round(score / maximum, 4) if maximum else None,
            "penalty_points": sum(
                int(value.get("penalty", 0))
                for value in valid
                if value.get("valid") is True
            ),
            "word_limit_violations": sum(
                int(value.get("word_limit_penalty", 0)) > 0
                for value in valid
                if value.get("valid") is True
            ),
            "point_counts": dict(point_counts),
            "critical_errors": sum(
                len(value.get("critical_errors_present", ())) for value in valid
            ),
        }
    summary: dict[str, Any] = {
        "all_judgments_valid": all_valid,
        **arm_summaries,
    }
    failures: list[str] = []
    if not all_valid:
        failures.append("at least one answer judgment was invalid")
    if not skip_web:
        mcp_score = arm_summaries["mcp"]["score"]
        web_score = arm_summaries["web"]["score"]
        paired = {"mcp_higher": 0, "web_higher": 0, "ties": 0}
        valid_pairs = 0
        for item in assessments:
            mcp = item.get("mcp")
            web = item.get("web")
            if (
                not isinstance(mcp, dict)
                or not isinstance(web, dict)
                or mcp.get("valid") is not True
                or web.get("valid") is not True
            ):
                continue
            valid_pairs += 1
            mcp_value = int(mcp.get("score", 0))
            web_value = int(web.get("score", 0))
            key = (
                "mcp_higher"
                if mcp_value > web_value
                else "web_higher"
                if web_value > mcp_value
                else "ties"
            )
            paired[key] += 1
        summary["paired_score"] = paired
        summary["valid_pairs"] = valid_pairs
        if mcp_score <= web_score:
            failures.append("MCP aggregate answer-quality score did not exceed web")
    return summary, failures


def run_source_led_answer_benchmark(argv: list[str] | None = None) -> int:
    validate_answer_rubrics(MULTI_PART_ANSWER_RUBRICS, SOURCE_LED_QUESTIONS)
    case_ids = tuple(rubric.scenario_id for rubric in MULTI_PART_ANSWER_RUBRICS)
    parser = argparse.ArgumentParser(
        description="Compare multi-part answer quality using MCP and official web."
    )
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--reasoning", default="medium")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--judge-model", default="gpt-5.6-sol")
    parser.add_argument("--judge-reasoning", default="high")
    parser.add_argument("--judge-timeout", type=int, default=300)
    parser.add_argument("--case-id", action="append", choices=case_ids)
    parser.add_argument("--kind", action="append", choices=_KINDS)
    parser.add_argument("--skip-web", action="store_true")
    parser.add_argument("--input-report", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("--output must name a new file")

    selected = tuple(
        rubric
        for rubric in MULTI_PART_ANSWER_RUBRICS
        if (not args.case_id or rubric.scenario_id in set(args.case_id))
        and (not args.kind or rubric.kind in set(args.kind))
    )
    if not selected:
        parser.error("no multi-part questions selected")
    source_snapshot = None
    retrieval_run = None
    model = args.model
    reasoning = args.reasoning
    skip_web = args.skip_web
    if args.input_report is None:
        comparisons = tuple(
            answer_comparison(rubric.scenario_id) for rubric in selected
        )
        retrieval_reports = comparison_reports(
            comparisons,
            model=model,
            reasoning=reasoning,
            timeout=args.timeout,
            skip_web=skip_web,
        )
    else:
        try:
            frozen = json.loads(args.input_report.read_text(encoding="utf-8"))
            input_digest = sha256(args.input_report.read_bytes()).hexdigest()
            (
                retrieval_reports,
                source_snapshot,
                retrieval_run,
                model,
                reasoning,
                skip_web,
            ) = _frozen_retrieval_run(frozen, selected, input_digest)
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
            parser.error(f"invalid --input-report: {error}")
    assessments = assess_answers(
        rubrics=selected,
        reports=retrieval_reports,
        judge_model=args.judge_model,
        judge_reasoning=args.judge_reasoning,
        judge_timeout=args.judge_timeout,
        skip_web=skip_web,
    )
    report = assemble_answer_report(
        rubrics=selected,
        retrieval_reports=retrieval_reports,
        assessments=assessments,
        model=model,
        reasoning=reasoning,
        judge_model=args.judge_model,
        judge_reasoning=args.judge_reasoning,
        skip_web=skip_web,
        source_snapshot=source_snapshot,
        retrieval_run=retrieval_run,
    )
    _emit_report(report, args.output)
    if not report["completed"]:
        return 2
    if skip_web:
        return 0 if report.get("diagnostic_passed") is True else 1
    return 0 if report.get("claim_passed") is True else 1


def _emit_report(report: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        )


def _frozen_retrieval_run(
    value: object,
    rubrics: tuple[AnswerRubric, ...],
    input_sha256: str,
) -> tuple[
    tuple[dict[str, Any], ...],
    dict[str, Any],
    dict[str, Any],
    str,
    str,
    bool,
]:
    if not isinstance(value, dict):
        raise ValueError("report is not a JSON object")
    raw_questions = value.get("per_question")
    if not isinstance(raw_questions, list):
        raise ValueError("report has no per-question responses")
    by_case: dict[str, dict[str, Any]] = {}
    for item in raw_questions:
        if not isinstance(item, dict) or not isinstance(item.get("case_id"), str):
            raise ValueError("report contains a question without a case id")
        if item["case_id"] in by_case:
            raise ValueError(f"duplicate case id: {item['case_id']}")
        by_case[item["case_id"]] = item
    reports: list[dict[str, Any]] = []
    for rubric in rubrics:
        item = by_case.get(rubric.scenario_id)
        if item is None:
            raise ValueError(f"report is missing {rubric.scenario_id}")
        current_question = _QUESTION_BY_ID[rubric.scenario_id].question
        if item.get("question") != current_question:
            raise ValueError(f"question text differs for {rubric.scenario_id}")
        reports.append(item)
    serialized_evaluators = {
        json.dumps(item.get("evaluator"), sort_keys=True, separators=(",", ":"))
        for item in reports
        if isinstance(item.get("evaluator"), dict)
    }
    if len(serialized_evaluators) != 1 or any(
        not isinstance(item.get("evaluator"), dict) for item in reports
    ):
        raise ValueError("report has inconsistent per-question evaluator identity")
    retrieval_evaluator = json.loads(next(iter(serialized_evaluators)))
    source_snapshot = value.get("source_snapshot")
    if not isinstance(source_snapshot, dict):
        raise ValueError("report has no source snapshot")
    model = value.get("model")
    reasoning = value.get("reasoning")
    if not isinstance(model, str) or not isinstance(reasoning, str):
        raise ValueError("report has no retrieval model identity")
    mode = value.get("comparison_mode")
    if mode not in {"paired", "mcp_only_diagnostic"}:
        raise ValueError("report has an unknown comparison mode")
    retrieval_run = {
        "input_report_sha256": input_sha256,
        "benchmark_id": value.get("benchmark_id"),
        "execution_run_id": value.get("execution_run_id"),
        "generated_at": value.get("generated_at"),
        "retrieval_evaluator": retrieval_evaluator,
        "assembled_report_evaluator": value.get("evaluator"),
    }
    return (
        tuple(reports),
        source_snapshot,
        retrieval_run,
        model,
        reasoning,
        mode == "mcp_only_diagnostic",
    )


def main(argv: list[str] | None = None) -> int:
    return run_source_led_answer_benchmark(argv)


if __name__ == "__main__":
    raise SystemExit(main())
