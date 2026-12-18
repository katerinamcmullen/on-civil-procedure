from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import median
from typing import Any
from uuid import uuid4

from .benchmark_scoring import (
    ExpectedBenchmark,
    ExpectedResult,
    ExpectedSourceReference,
)
from .lawyer_research_benchmark import (
    BENCHMARK_VERSION,
    CENTRAL_EAST_AUTHORITY,
    CENTRAL_EAST_SOURCE,
    CENTRAL_EAST_URL,
    EAST_AUTHORITY,
    EAST_SOURCE,
    EAST_URL,
    EVALUATOR_SHA256,
    FEES_URL,
    PROVINCIAL_AUTHORITY,
    PROVINCIAL_SOURCE,
    PROVINCIAL_URL,
    RULES_AUTHORITY,
    RULES_SOURCE,
    RULES_URL,
    LawyerResearchExpectedBenchmark,
    LawyerResearchScenario,
    LawyerResearchSource,
    evaluator_metadata,
    lawyer_research_mcp_evidence,
    lawyer_research_mcp_failures,
    mcp_prompt,
    regional_page_digest,
    score_lawyer_research,
    web_prompt,
)
from .mcp_web_comparison import (
    McpWebComparison,
    OfficialPageSnapshot,
    comparison_reports,
    source_quality_metrics,
)
from .source_snapshots import (
    FEES_CONTENT_SHA256,
    PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    RULES_CONTENT_SHA256,
)

HOLDOUT_VERSION = "holdout-v1"
CENTRAL_SOUTH_SOURCE = "Consolidated Practice Direction for the Central South Region"
SOUTHWEST_SOURCE = "Consolidated Practice Direction for the Southwest Region"
CENTRAL_SOUTH_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-central-south-region/"
)
SOUTHWEST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-southwest-region-2/"
)
CENTRAL_SOUTH_AUTHORITY = "authority.scj-central-south-consolidated-practice-direction"
SOUTHWEST_AUTHORITY = "authority.scj-southwest-consolidated-practice-direction"

HOLDOUT_SCENARIOS = (
    LawyerResearchScenario(
        "central-south-short-motion-package",
        "A Hamilton civil motion is expected to take 45 minutes. What "
        "short-motion classification, affidavit limits, draft-order requirement, "
        "confirmation deadline, and Case Center deadline apply?",
    ),
    LawyerResearchScenario(
        "simplified-procedure-discovery-boundaries",
        "An action is proceeding under Simplified Procedure. What "
        "affidavit-of-documents, written-discovery, oral-discovery, and "
        "cross-examination limits differ from ordinary procedure?",
    ),
    LawyerResearchScenario(
        "ottawa-mandatory-mediation-before-set-down",
        "An ordinary Ottawa action has delivered its first defence and has not "
        "been exempted from mediation. What does the province-wide mediation "
        "Rule ordinarily require, and what does the East Region direction change "
        "before the action is set down?",
    ),
    LawyerResearchScenario(
        "central-east-administrative-dismissal",
        "A Central East action is approaching administrative dismissal and the "
        "parties cannot agree on a timetable. What route applies to a consent "
        "timetable, and what route applies to a contested status-hearing request?",
    ),
    LawyerResearchScenario(
        "mode-order-versus-presumption",
        "A civil motion is presumptively virtual, but the judge has ordered an "
        "in-person hearing. Which direction controls, and what process applies "
        "when a party seeks a different mode before an order is made?",
    ),
    LawyerResearchScenario(
        "southwest-special-appointment",
        "A London civil motion will exceed the short-motion limit. Which "
        "special-appointment route, confirmation requirements, and Case Center "
        "steps apply?",
    ),
)
HOLDOUT_CASE_IDS = tuple(item.scenario_id for item in HOLDOUT_SCENARIOS)

_SOURCES = (
    LawyerResearchSource(
        RULES_SOURCE, RULES_URL, RULES_AUTHORITY, ("provision.rules-",)
    ),
    LawyerResearchSource(
        PROVINCIAL_SOURCE,
        PROVINCIAL_URL,
        PROVINCIAL_AUTHORITY,
        ("provision.scj-civil-pd-",),
        PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    ),
    LawyerResearchSource(
        CENTRAL_SOUTH_SOURCE,
        CENTRAL_SOUTH_URL,
        CENTRAL_SOUTH_AUTHORITY,
        ("provision.scj-central-south-pd-",),
        regional_page_digest(CENTRAL_SOUTH_URL),
    ),
    LawyerResearchSource(
        SOUTHWEST_SOURCE,
        SOUTHWEST_URL,
        SOUTHWEST_AUTHORITY,
        ("provision.scj-southwest-pd-",),
        regional_page_digest(SOUTHWEST_URL),
    ),
    LawyerResearchSource(
        CENTRAL_EAST_SOURCE,
        CENTRAL_EAST_URL,
        CENTRAL_EAST_AUTHORITY,
        ("provision.scj-central-east-pd-",),
        regional_page_digest(CENTRAL_EAST_URL),
    ),
    LawyerResearchSource(
        EAST_SOURCE,
        EAST_URL,
        EAST_AUTHORITY,
        ("provision.scj-east-pd-",),
        regional_page_digest(EAST_URL),
    ),
)
_EXPECTED_RESULTS = {
    "central-south-short-motion-package": ExpectedResult(
        source_references=(
            ExpectedSourceReference(CENTRAL_SOUTH_SOURCE, "129"),
            ExpectedSourceReference(CENTRAL_SOUTH_SOURCE, "131"),
            ExpectedSourceReference(CENTRAL_SOUTH_SOURCE, "132"),
            ExpectedSourceReference(
                CENTRAL_SOUTH_SOURCE,
                "133",
                equivalent_pinpoints=("149",),
            ),
            ExpectedSourceReference(CENTRAL_SOUTH_SOURCE, "134"),
        ),
    ),
    "simplified-procedure-discovery-boundaries": ExpectedResult(
        source_references=(
            ExpectedSourceReference(RULES_SOURCE, "76.03"),
            ExpectedSourceReference(RULES_SOURCE, "76.04"),
        ),
        optional_source_references=tuple(
            ExpectedSourceReference(RULES_SOURCE, pinpoint)
            for pinpoint in (
                "30.03",
                "31.05.1",
                "35",
                "35.01",
                "39.02",
                "39.03",
            )
        ),
    ),
    "ottawa-mandatory-mediation-before-set-down": ExpectedResult(
        source_references=(
            ExpectedSourceReference(RULES_SOURCE, "24.1.09"),
            ExpectedSourceReference(EAST_SOURCE, "38"),
        ),
        optional_source_references=(
            ExpectedSourceReference(EAST_SOURCE, "39"),
            ExpectedSourceReference(EAST_SOURCE, "40"),
        ),
    ),
    "central-east-administrative-dismissal": ExpectedResult(
        source_references=(
            ExpectedSourceReference(RULES_SOURCE, "48.14"),
            ExpectedSourceReference(CENTRAL_EAST_SOURCE, "136"),
            ExpectedSourceReference(CENTRAL_EAST_SOURCE, "paragraphs 137 to 138"),
        )
    ),
    "mode-order-versus-presumption": ExpectedResult(
        source_references=(
            ExpectedSourceReference(RULES_SOURCE, "1.08"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "55"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "56(vi)"),
        )
    ),
    "southwest-special-appointment": ExpectedResult(
        source_references=(
            ExpectedSourceReference(SOUTHWEST_SOURCE, "paragraphs 20 to 26"),
            ExpectedSourceReference(SOUTHWEST_SOURCE, "paragraphs 36 to 37"),
            ExpectedSourceReference(SOUTHWEST_SOURCE, "paragraphs 38 to 40"),
            ExpectedSourceReference(RULES_SOURCE, "37.10.1"),
            ExpectedSourceReference(RULES_SOURCE, "4.05.3"),
        ),
        optional_source_references=(
            ExpectedSourceReference(PROVINCIAL_SOURCE, "22"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "23"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "26"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "28"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "29"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "31"),
            ExpectedSourceReference(PROVINCIAL_SOURCE, "37"),
            ExpectedSourceReference(SOUTHWEST_SOURCE, "32"),
            ExpectedSourceReference(SOUTHWEST_SOURCE, "33"),
            ExpectedSourceReference(RULES_SOURCE, "37.10"),
        ),
    ),
}

_REQUIRED_PROVISION_IDS = {
    "central-south-short-motion-package": frozenset(
        {
            "provision.scj-central-south-pd-129",
            "provision.scj-central-south-pd-130-to-134",
        }
    ),
    "simplified-procedure-discovery-boundaries": frozenset(
        {"provision.rules-76.03", "provision.rules-76.04"}
    ),
    "ottawa-mandatory-mediation-before-set-down": frozenset(
        {
            "provision.rules-24.1.09",
            "provision.scj-east-pd-38-ottawa-mediation-timing",
        }
    ),
    "central-east-administrative-dismissal": frozenset(
        {
            "provision.rules-48.14",
            "provision.scj-central-east-pd-136",
            "provision.scj-central-east-pd-137-to-138",
        }
    ),
    "mode-order-versus-presumption": frozenset(
        {
            "provision.rules-1.08",
            "provision.scj-civil-pd-55",
            "provision.scj-civil-pd-56-6",
        }
    ),
    "southwest-special-appointment": frozenset(
        {
            "provision.rules-4.05.3",
            "provision.rules-37.10.1",
            "provision.scj-southwest-pd-20-to-26-civil-case-center",
            "provision.scj-southwest-pd-36-to-37-special-appointment-readiness",
            "provision.scj-southwest-pd-38-to-40-special-factum-date-control",
        }
    ),
}


def expected_holdout(
    case_ids: tuple[str, ...] = HOLDOUT_CASE_IDS,
) -> LawyerResearchExpectedBenchmark:
    _validate_case_ids(case_ids)
    required_sources = _required_sources(case_ids)
    return LawyerResearchExpectedBenchmark(
        common=ExpectedBenchmark(
            results={case_id: _EXPECTED_RESULTS[case_id] for case_id in case_ids},
            required_official_urls=tuple(source.url for source in required_sources),
        ),
        required_provision_ids=frozenset(
            provision_id
            for case_id in case_ids
            for provision_id in _REQUIRED_PROVISION_IDS[case_id]
        ),
        required_authority_ids=frozenset(
            source.authority_id
            for source in required_sources
            if source.authority_id is not None
        ),
        required_form_ids=frozenset(),
    )


def response_schema(
    selected: tuple[LawyerResearchScenario, ...],
) -> dict[str, Any]:
    scenario_ids = [scenario.scenario_id for scenario in selected]
    scenario_schema: dict[str, Any] = (
        {"type": "string", "const": scenario_ids[0]}
        if len(scenario_ids) == 1
        else {"type": "string", "enum": scenario_ids}
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "minItems": len(selected),
                "maxItems": len(selected),
                "items": {
                    "type": "object",
                    "properties": {
                        "scenario_id": scenario_schema,
                        "answer": {"type": "string", "maxLength": 1200},
                        "source_references": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source": {
                                        "type": "string",
                                        "enum": [source.title for source in _SOURCES],
                                    },
                                    "pinpoint": {
                                        "type": "string",
                                        "minLength": 1,
                                        "maxLength": 160,
                                    },
                                },
                                "required": ["source", "pinpoint"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["scenario_id", "answer", "source_references"],
                    "additionalProperties": False,
                },
            },
            "official_urls": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["results", "official_urls"],
        "additionalProperties": False,
    }


def holdout_comparison(case_id: str) -> McpWebComparison:
    _validate_case_ids((case_id,))
    scenario = next(item for item in HOLDOUT_SCENARIOS if item.scenario_id == case_id)
    oracle_sources = _oracle_sources((case_id,))
    return McpWebComparison(
        benchmark_id=(
            f"ontario-lawyer-source-retrieval-{BENCHMARK_VERSION}-{HOLDOUT_VERSION}-"
            f"{case_id}"
        ),
        description="Run one frozen blind Ontario lawyer-retrieval holdout.",
        scope=(
            "The same previously unseen lawyer question and same model settings run "
            "once with Ontario MCP retrieval and once with live official-web search. "
            "Generated prose is retained but not scored."
        ),
        temporary_prefix="ontario-lawyer-research-holdout-",
        response_schema=response_schema((scenario,)),
        mcp_prompt=lambda: mcp_prompt((scenario,)),
        web_prompt=lambda: web_prompt((scenario,)),
        expected=lambda: expected_holdout((case_id,)),
        score=score_lawyer_research,
        mcp_failures=lawyer_research_mcp_failures,
        mcp_evidence=lawyer_research_mcp_evidence,
        reasoning="medium",
        official_page_snapshots=tuple(
            OfficialPageSnapshot(source.url, source.content_sha256)
            for source in oracle_sources
            if source.content_sha256 is not None and source.url != FEES_URL
        ),
        oracle_sha256=_oracle_sha256((case_id,)),
        evaluator=holdout_evaluator_metadata(),
        rules_content_sha256=RULES_CONTENT_SHA256,
        fees_content_sha256=(
            FEES_CONTENT_SHA256
            if any(source.url == FEES_URL for source in oracle_sources)
            else None
        ),
    )


def holdout_evaluator_metadata() -> dict[str, str]:
    base = evaluator_metadata()
    return {
        **base,
        "evaluator_sha256": sha256(
            EVALUATOR_SHA256.encode() + b"\0" + Path(__file__).read_bytes()
        ).hexdigest(),
        "holdout_version": HOLDOUT_VERSION,
    }


def holdout_report(
    *,
    model: str,
    reasoning: str,
    reports: tuple[dict[str, Any], ...],
    case_ids: tuple[str, ...] = HOLDOUT_CASE_IDS,
) -> dict[str, Any]:
    _validate_case_ids(case_ids)
    if len(reports) != len(case_ids):
        raise ValueError("one comparison report is required per holdout question")
    scenario_by_id = {item.scenario_id: item for item in HOLDOUT_SCENARIOS}
    questions = tuple(
        _question_report(scenario_by_id[case_id], report)
        for case_id, report in zip(case_ids, reports, strict=True)
    )
    completed = all(question["completed"] for question in questions)
    mcp_score = _score_total(questions, "mcp", "common_score")
    web_score = _score_total(questions, "web", "common_score")
    failures: list[str] = []
    if not completed:
        failures.append("at least one paired holdout did not complete")
    if not all(_arm_value(question, "web", "valid") is True for question in questions):
        failures.append("at least one web arm was not a valid comparison run")
    if not all(
        _arm_value(question, "mcp", "evidence", "complete") is True
        for question in questions
    ):
        failures.append("MCP did not expose every required holdout record")
    if mcp_score <= web_score:
        failures.append("MCP aggregate common score did not exceed web")
    timestamp = datetime.now(timezone.utc).isoformat()
    return {
        "completed": completed,
        "benchmark_id": (
            f"ontario-lawyer-source-retrieval-{BENCHMARK_VERSION}-{HOLDOUT_VERSION}"
        ),
        "holdout_version": HOLDOUT_VERSION,
        "oracle_sha256": _oracle_sha256(case_ids),
        "evaluator": holdout_evaluator_metadata(),
        "source_snapshots": {
            case_id: report.get("source_snapshot")
            for case_id, report in zip(case_ids, reports, strict=True)
        },
        "model": model,
        "reasoning": reasoning,
        "execution_run_id": uuid4().hex,
        "response_sha256": _response_sha256(questions),
        "generated_under_evaluator": BENCHMARK_VERSION,
        "scored_under_evaluator": BENCHMARK_VERSION,
        "rescore_of": None,
        "generated_at": timestamp,
        "scored_at": timestamp,
        "questions": len(questions),
        "retrieval_quality": {
            "mcp": _arm_quality(questions, "mcp"),
            "web": _arm_quality(questions, "web"),
            "paired_common_score": _paired_score(questions),
        },
        "mcp_evidence": _aggregate_evidence(questions),
        "mcp_retrieval_path": _aggregate_paths(questions),
        "latency_seconds": _latency_report(questions),
        "claim_passed": not failures,
        "claim_failures": failures,
        "per_question": list(questions),
    }


def _question_report(
    scenario: LawyerResearchScenario,
    report: dict[str, Any],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "scenario_id": scenario.scenario_id,
        "question": scenario.question,
        "completed": report.get("completed") is True,
    }
    for field in ("source_preflight_error", "mcp_error", "web_error"):
        if field in report:
            result[field] = report[field]
    for arm in ("mcp", "web"):
        raw = report.get(arm)
        if not isinstance(raw, dict):
            continue
        arm_report = dict(raw)
        if arm == "mcp" and isinstance(arm_report.get("evidence"), dict):
            evidence = dict(arm_report["evidence"])
            path = evidence.get("retrieval_path")
            if isinstance(path, dict):
                path = dict(path)
                failed_calls = arm_report.get("failed_tool_calls")
                path["failed_tool_calls"] = (
                    len(failed_calls) if isinstance(failed_calls, list) else 0
                )
                exact = arm_report.get("exact_pinpoint_recall")
                path["evidence_to_final_pinpoint_transfer"] = {
                    "measurable": evidence.get("complete") is True
                    and isinstance(exact, dict),
                    "found": exact.get("found") if isinstance(exact, dict) else None,
                    "required": exact.get("required")
                    if isinstance(exact, dict)
                    else None,
                    "rate": exact.get("rate") if isinstance(exact, dict) else None,
                }
                evidence["retrieval_path"] = path
            arm_report["evidence"] = evidence
        result[arm] = arm_report
    mcp_elapsed = _arm_value(result, "mcp", "elapsed_seconds")
    web_elapsed = _arm_value(result, "web", "elapsed_seconds")
    if isinstance(mcp_elapsed, (int, float)) and isinstance(web_elapsed, (int, float)):
        result["faster_arm"] = (
            "tie"
            if mcp_elapsed == web_elapsed
            else "mcp"
            if mcp_elapsed < web_elapsed
            else "web"
        )
        result["elapsed_difference_seconds"] = round(abs(mcp_elapsed - web_elapsed), 3)
    return result


def _arm_quality(
    questions: tuple[dict[str, Any], ...],
    arm: str,
) -> dict[str, Any]:
    common_score = _score_total(questions, arm, "common_score")
    maximum = _score_total(questions, arm, "common_score_maximum")
    exact = _sum_metric(questions, arm, "exact_pinpoint_recall")
    sources = _sum_metric(questions, arm, "final_source_identity_recall")
    return {
        "strict_exact_citation_output_passes": sum(
            _arm_value(question, arm, "passed") is True for question in questions
        ),
        "common_score": common_score,
        "common_score_maximum": maximum,
        "exact_pinpoint_recall": exact,
        "final_source_identity_recall": sources,
    }


def _sum_metric(
    questions: tuple[dict[str, Any], ...],
    arm: str,
    metric: str,
) -> dict[str, int | float | None]:
    found = 0
    required = 0
    for question in questions:
        value = _arm_value(question, arm, metric)
        if isinstance(value, dict):
            found += int(value.get("found", 0))
            required += int(value.get("required", 0))
    return {"found": found, "required": required, "rate": _rate(found, required)}


def _aggregate_evidence(
    questions: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    found = 0
    required = 0
    complete = 0
    missing: dict[str, list[str]] = {}
    for question in questions:
        evidence = _arm_value(question, "mcp", "evidence")
        if not isinstance(evidence, dict):
            missing[question["scenario_id"]] = ["evidence report missing"]
            continue
        complete += evidence.get("complete") is True
        found += int(evidence.get("required_records_found", 0))
        required += int(evidence.get("required_records_total", 0))
        missing_ids = evidence.get("missing_record_ids")
        if isinstance(missing_ids, list) and missing_ids:
            missing[question["scenario_id"]] = [str(item) for item in missing_ids]
    return {
        "questions_complete": complete,
        "questions_total": len(questions),
        "required_records_found": found,
        "required_records_total": required,
        "missing_by_question": missing,
    }


def _aggregate_paths(
    questions: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    first = [0, 0]
    first_five = [0, 0]
    ranks: list[int] = []
    ranks_required = 0
    discovery_calls: list[int] = []
    evidence_calls: list[int] = []
    typed_records: list[int] = []
    typed_records_by_kind: dict[str, int] = {}
    failed = 0
    transfer = [0, 0]
    transfer_questions = 0
    measured = 0
    for question in questions:
        path = _arm_value(question, "mcp", "evidence", "retrieval_path")
        if not isinstance(path, dict):
            continue
        measured += 1
        for totals, name in (
            (first, "first_search_required_recall"),
            (first_five, "required_records_in_first_five"),
        ):
            metric = path.get(name)
            if isinstance(metric, dict):
                totals[0] += int(metric.get("found", 0))
                totals[1] += int(metric.get("required", 0))
        rank_map = path.get("best_required_record_rank")
        if isinstance(rank_map, dict):
            ranks_required += len(rank_map)
            ranks.extend(value for value in rank_map.values() if isinstance(value, int))
        discovery_call_count = path.get("tool_calls_to_discovery_complete")
        if isinstance(discovery_call_count, int):
            discovery_calls.append(discovery_call_count)
        evidence_call_count = path.get("tool_calls_to_evidence_complete")
        if isinstance(evidence_call_count, int):
            evidence_calls.append(evidence_call_count)
        inventory = path.get("typed_records_returned")
        if isinstance(inventory, dict):
            total = inventory.get("total")
            if isinstance(total, int):
                typed_records.append(total)
            by_kind = inventory.get("by_kind")
            if isinstance(by_kind, dict):
                for kind, count in by_kind.items():
                    if isinstance(kind, str) and isinstance(count, int):
                        typed_records_by_kind[kind] = (
                            typed_records_by_kind.get(kind, 0) + count
                        )
        failed += int(path.get("failed_tool_calls", 0))
        observed_transfer = path.get("evidence_to_final_pinpoint_transfer")
        if (
            isinstance(observed_transfer, dict)
            and observed_transfer.get("measurable") is True
        ):
            transfer_questions += 1
            transfer[0] += int(observed_transfer.get("found", 0))
            transfer[1] += int(observed_transfer.get("required", 0))
    return {
        "questions_measured": measured,
        "first_search_required_recall": _ratio(first),
        "best_required_record_rank": {
            "ranked": len(ranks),
            "required": ranks_required,
            "median": round(median(ranks), 3) if ranks else None,
            "p90": round(_percentile(ranks, 0.9), 3) if ranks else None,
        },
        "required_records_in_first_five": _ratio(first_five),
        "tool_calls_to_discovery_complete": _count_summary(discovery_calls),
        "tool_calls_to_evidence_complete": _count_summary(evidence_calls),
        "typed_records_returned_total": _count_summary(typed_records),
        "typed_records_returned_by_kind": dict(sorted(typed_records_by_kind.items())),
        "failed_tool_calls": failed,
        "evidence_to_final_pinpoint_transfer": {
            **_ratio(transfer),
            "questions": transfer_questions,
        },
    }


def _latency_report(questions: tuple[dict[str, Any], ...]) -> dict[str, Any]:
    mcp = _elapsed(questions, "mcp")
    web = _elapsed(questions, "web")
    differences = [
        float(mcp_elapsed) - float(web_elapsed)
        for question in questions
        if isinstance(
            (mcp_elapsed := _arm_value(question, "mcp", "elapsed_seconds")),
            (int, float),
        )
        and isinstance(
            (web_elapsed := _arm_value(question, "web", "elapsed_seconds")),
            (int, float),
        )
    ]
    return {
        "mcp": _count_summary(mcp),
        "web": _count_summary(web),
        "paired": {
            "mcp_faster": sum(value < 0 for value in differences),
            "web_faster": sum(value > 0 for value in differences),
            "ties": sum(value == 0 for value in differences),
            "median_mcp_minus_web": round(median(differences), 3)
            if differences
            else None,
        },
    }


def _elapsed(questions: tuple[dict[str, Any], ...], arm: str) -> list[float]:
    return [
        float(value)
        for question in questions
        if isinstance(
            (value := _arm_value(question, arm, "elapsed_seconds")), (int, float)
        )
    ]


def _paired_score(questions: tuple[dict[str, Any], ...]) -> dict[str, int]:
    result = {"mcp_higher": 0, "web_higher": 0, "ties": 0}
    for question in questions:
        mcp = int(_arm_value(question, "mcp", "common_score") or 0)
        web = int(_arm_value(question, "web", "common_score") or 0)
        key = "mcp_higher" if mcp > web else "web_higher" if web > mcp else "ties"
        result[key] += 1
    return result


def _score_total(questions: tuple[dict[str, Any], ...], arm: str, field: str) -> int:
    return sum(int(_arm_value(question, arm, field) or 0) for question in questions)


def _arm_value(question: dict[str, Any], arm: str, *path: str) -> Any:
    value: Any = question.get(arm)
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _count_summary(values: list[int] | list[float]) -> dict[str, int | float | None]:
    return {
        "samples": len(values),
        "total": round(sum(values), 3) if values else None,
        "median": round(median(values), 3) if values else None,
        "p90": round(_percentile(values, 0.9), 3) if values else None,
    }


def _ratio(values: list[int]) -> dict[str, int | float | None]:
    return {
        "found": values[0],
        "required": values[1],
        "rate": _rate(values[0], values[1]),
    }


def _rate(found: int, required: int) -> float | None:
    return round(found / required, 4) if required else None


def _percentile(values: list[int] | list[float], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def _required_sources(
    case_ids: tuple[str, ...],
) -> tuple[LawyerResearchSource, ...]:
    titles = {
        reference.source
        for case_id in case_ids
        for reference in _EXPECTED_RESULTS[case_id].source_references
    }
    return tuple(source for source in _SOURCES if source.title in titles)


def _oracle_sources(
    case_ids: tuple[str, ...],
) -> tuple[LawyerResearchSource, ...]:
    titles = {
        reference.source
        for case_id in case_ids
        for reference in (
            *_EXPECTED_RESULTS[case_id].source_references,
            *_EXPECTED_RESULTS[case_id].optional_source_references,
        )
    }
    return tuple(source for source in _SOURCES if source.title in titles)


def _validate_case_ids(case_ids: tuple[str, ...]) -> None:
    if not case_ids or len(case_ids) != len(set(case_ids)):
        raise ValueError("holdout case ids must be nonempty and unique")
    unknown = next(
        (case_id for case_id in case_ids if case_id not in HOLDOUT_CASE_IDS), None
    )
    if unknown is not None:
        raise ValueError(f"unknown holdout case: {unknown}")


def _oracle_sha256(case_ids: tuple[str, ...]) -> str:
    payload = {
        "version": HOLDOUT_VERSION,
        "questions": [
            {
                "scenario_id": scenario.scenario_id,
                "question": scenario.question,
            }
            for scenario in HOLDOUT_SCENARIOS
            if scenario.scenario_id in case_ids
        ],
        "expected": {
            case_id: {
                "required_references": [
                    {"source": item.source, "pinpoint": item.pinpoint}
                    for item in _EXPECTED_RESULTS[case_id].source_references
                ],
                "optional_references": [
                    {"source": item.source, "pinpoint": item.pinpoint}
                    for item in _EXPECTED_RESULTS[case_id].optional_source_references
                ],
                "required_provision_ids": sorted(_REQUIRED_PROVISION_IDS[case_id]),
            }
            for case_id in case_ids
        },
    }
    return sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _response_sha256(questions: tuple[dict[str, Any], ...]) -> str:
    payload = [
        {
            "scenario_id": item["scenario_id"],
            "mcp": _arm_value(item, "mcp", "response"),
            "web": _arm_value(item, "web", "response"),
        }
        for item in questions
    ]
    return sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def rescore_frozen_holdout_report(frozen: dict[str, Any]) -> dict[str, Any]:
    raw_questions = frozen.get("per_question")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ValueError("frozen holdout has no per-question results")
    case_ids = tuple(_frozen_scenario_id(item) for item in raw_questions)
    _validate_case_ids(case_ids)
    reports = tuple(
        _rescore_frozen_question(item, case_id)
        for item, case_id in zip(raw_questions, case_ids, strict=True)
    )
    report = holdout_report(
        model=str(frozen.get("model", "unknown")),
        reasoning=str(frozen.get("reasoning", "unknown")),
        reports=reports,
        case_ids=case_ids,
    )
    source_bytes = json.dumps(
        frozen,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    report["benchmark_id"] += "-offline-rescore"
    report["execution_run_id"] = str(
        frozen.get("execution_run_id") or f"legacy-{report['response_sha256'][:16]}"
    )
    report["generated_under_evaluator"] = _frozen_evaluator_version(frozen)
    report["generated_at"] = frozen.get("generated_at")
    report["rescore_of"] = {
        "benchmark_id": frozen.get("benchmark_id"),
        "oracle_sha256": frozen.get("oracle_sha256"),
        "report_sha256": sha256(source_bytes).hexdigest(),
        "tool_trace_available": True,
        "evidence_status": "preserved from the fresh execution artifact",
    }
    source_snapshots = frozen.get("source_snapshots")
    if isinstance(source_snapshots, dict):
        report["source_snapshots"] = source_snapshots
    return report


def _frozen_scenario_id(value: object) -> str:
    scenario_id = value.get("scenario_id") if isinstance(value, dict) else None
    if not isinstance(scenario_id, str):
        raise ValueError("frozen holdout has an invalid scenario id")
    return scenario_id


def _frozen_evaluator_version(frozen: dict[str, Any]) -> str:
    generated = frozen.get("generated_under_evaluator")
    if isinstance(generated, str) and generated:
        return generated
    evaluator = frozen.get("evaluator")
    if isinstance(evaluator, dict) and isinstance(evaluator.get("version"), str):
        return str(evaluator["version"])
    return "unknown"


def _rescore_frozen_question(value: object, case_id: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"invalid frozen result for {case_id}")
    expected = expected_holdout((case_id,))
    result: dict[str, Any] = {
        "completed": value.get("completed") is True,
        "benchmark_id": case_id,
    }
    for arm in ("mcp", "web"):
        old_arm = value.get(arm)
        if not isinstance(old_arm, dict) or not isinstance(
            old_arm.get("response"), dict
        ):
            continue
        score = score_lawyer_research(old_arm["response"], expected)
        operational_failures = _frozen_operational_failures(
            old_arm.get("failures"), arm=arm
        )
        evidence_failures: tuple[str, ...] = ()
        evidence = old_arm.get("evidence")
        if arm == "mcp" and isinstance(evidence, dict):
            missing = evidence.get("missing_record_ids")
            if evidence.get("complete") is not True:
                suffix = (
                    ": " + ", ".join(str(item) for item in missing)
                    if isinstance(missing, list) and missing
                    else ""
                )
                evidence_failures = (f"MCP evidence incomplete{suffix}",)
        failures = (*score.failures, *operational_failures, *evidence_failures)
        rescored = {
            field: old_arm.get(field)
            for field in (
                "elapsed_seconds",
                "model",
                "reasoning",
                "tool_calls",
                "failed_tool_calls",
            )
            if field in old_arm
        }
        rescored.update(
            {
                "passed": not failures,
                "valid": not operational_failures,
                "common_score": score.points,
                "common_score_maximum": score.maximum,
                "failures": list(failures),
                "response": old_arm["response"],
                **source_quality_metrics(score),
            }
        )
        if arm == "mcp" and isinstance(evidence, dict):
            rescored["evidence"] = evidence
        result[arm] = rescored
    return result


def _frozen_operational_failures(value: object, *, arm: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    prefix = "MCP arm used disallowed tools" if arm == "mcp" else "web arm"
    return tuple(
        item for item in value if isinstance(item, str) and item.startswith(prefix)
    )


def _emit(report: dict[str, Any], output: Path | None) -> None:
    rendered = json.dumps(report, indent=2)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the frozen six-question holdout.")
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--reasoning", default="medium")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--counterbalance-arms", action="store_true")
    parser.add_argument("--case-id", action="append", choices=HOLDOUT_CASE_IDS)
    parser.add_argument("--rescore", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.rescore is not None:
        frozen = json.loads(args.rescore.read_text(encoding="utf-8"))
        if not isinstance(frozen, dict):
            raise ValueError("frozen holdout report must be a JSON object")
        report = rescore_frozen_holdout_report(frozen)
        _emit(report, args.output)
        return 0 if report["claim_passed"] else 1
    case_ids = tuple(args.case_id) if args.case_id else HOLDOUT_CASE_IDS
    reports = comparison_reports(
        tuple(holdout_comparison(case_id) for case_id in case_ids),
        model=args.model,
        reasoning=args.reasoning,
        timeout=args.timeout,
        workers=args.workers,
        counterbalance_arms=args.counterbalance_arms,
    )
    report = holdout_report(
        model=args.model,
        reasoning=args.reasoning,
        reports=reports,
        case_ids=case_ids,
    )
    _emit(report, args.output)
    if not report["completed"]:
        return 2
    return 0 if report["claim_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
