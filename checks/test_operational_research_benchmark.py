from __future__ import annotations

from copy import deepcopy
from itertools import batched
from pathlib import Path
from typing import Any

from agent_checks.codex import McpResult
from agent_checks.operational_question_corpus import OPERATIONAL_V1_QUESTIONS
from agent_checks.operational_research_benchmark import (
    expected_operational_benchmark,
    operational_comparison_report,
    operational_mcp_evidence,
    operational_mcp_failures,
    rescore_frozen_operational_report,
    score_operational_research,
)
from ontario_civil_procedure import Registry, get_authority, search_palace


def test_operational_oracle_is_grounded_in_public_registry_records(
    ontario_registry: Path,
) -> None:
    expected = expected_operational_benchmark()

    with Registry.open(ontario_registry) as registry:
        by_authority: dict[str, list[str]] = {}
        for provision_id in expected.required_provision_ids:
            provision = registry.provision(provision_id)
            by_authority.setdefault(provision.authority_id, []).append(provision_id)
        results = tuple(
            McpResult(
                get_authority(
                    registry,
                    authority_id,
                    provision_ids=tuple(provision_ids),
                ).model_dump(mode="json")
            )
            for authority_id, authority_provisions in by_authority.items()
            for provision_ids in batched(authority_provisions, 20)
        )

    assert not operational_mcp_failures({}, expected, results)
    evidence = operational_mcp_evidence(expected, results)
    assert evidence["complete"] is True
    assert evidence["required_records_found"] == evidence["required_records_total"]


def test_direct_operational_source_search_is_valid_mcp_evidence(
    ontario_registry: Path,
) -> None:
    case_id = "newmarket-civil-pretrial-contact"
    question = next(
        item for item in OPERATIONAL_V1_QUESTIONS if item.scenario_id == case_id
    )
    expected = expected_operational_benchmark((case_id,))

    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, question.question, limit=5)
    mcp_results = (McpResult(result.model_dump(mode="json"), call_index=1),)

    assert not operational_mcp_failures({}, expected, mcp_results)
    path = operational_mcp_evidence(expected, mcp_results)["retrieval_path"]
    assert path["first_search_required_recall"] == {
        "found": 2,
        "required": 2,
        "rate": 1.0,
    }
    assert path["tool_calls_to_discovery_complete"] == 1
    assert path["tool_calls_to_evidence_complete"] == 1
    assert path["typed_records_returned"]["total"] > 0


def test_operational_score_requires_exact_source_selection() -> None:
    expected = expected_operational_benchmark()
    response: dict[str, Any] = {
        "results": [
            {
                "scenario_id": scenario_id,
                "answer": "Generated answer prose is not scored.",
                "source_references": [
                    {"source": reference.source, "pinpoint": reference.pinpoint}
                    for reference in result.source_references
                ],
            }
            for scenario_id, result in expected.common.results.items()
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    complete = score_operational_research(response, expected)
    assert complete.points == complete.maximum
    assert not complete.failures

    wrong_fee = deepcopy(response)
    result = next(
        item
        for item in wrong_fee["results"]
        if item["scenario_id"] == "fee-final-order-appeal"
    )
    result["source_references"][0]["pinpoint"] = (
        "section 1 (1), paragraph 3, subparagraph xi"
    )
    rejected_fee = score_operational_research(wrong_fee, expected)
    assert rejected_fee.points < rejected_fee.maximum
    assert any("fee-final-order-appeal" in failure for failure in rejected_fee.failures)

    homepage = deepcopy(response)
    homepage["official_urls"] = ["https://www.ontario.ca/"]
    rejected_url = score_operational_research(homepage, expected)
    assert rejected_url.points == rejected_url.maximum
    assert not rejected_url.failures
    assert rejected_url.official_links_found == 0


def test_online_filing_citation_must_identify_the_toronto_branch() -> None:
    expected = expected_operational_benchmark(("online-submission-status",))
    references = expected.common.results["online-submission-status"].source_references
    response: dict[str, Any] = {
        "results": [
            {
                "scenario_id": "online-submission-status",
                "answer": "Generated answer prose is not scored.",
                "source_references": [
                    {
                        "source": reference.source,
                        "pinpoint": (
                            "If your documents are accepted"
                            if reference.pinpoint.endswith(
                                "If your documents are accepted"
                            )
                            else reference.pinpoint
                        ),
                    }
                    for reference in references
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_operational_research(response, expected)

    assert score.points < score.maximum
    assert any("missing exact source" in failure for failure in score.failures)


def test_calendly_citation_must_identify_the_court_location() -> None:
    scenario_id = "sudbury-civil-pretrial-calendly"
    expected = expected_operational_benchmark((scenario_id,))
    reference = expected.common.results[scenario_id].source_references[0]
    response: dict[str, Any] = {
        "results": [
            {
                "scenario_id": scenario_id,
                "answer": "Generated answer prose is not scored.",
                "source_references": [
                    {
                        "source": reference.source,
                        "pinpoint": "Civil – Pre-Trial Conferences",
                    }
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_operational_research(response, expected)

    assert score.points < score.maximum
    assert any("missing exact source" in failure for failure in score.failures)


def test_operational_report_aggregates_paired_quality_and_latency() -> None:
    questions = OPERATIONAL_V1_QUESTIONS[:2]
    reports = tuple(
        {
            "completed": True,
            "benchmark_id": question.scenario_id,
            "mcp": {
                "passed": True,
                "common_score": 4,
                "common_score_maximum": 4,
                "elapsed_seconds": float(index),
                "evidence": {"complete": True},
            },
            "web": {
                "passed": False,
                "valid": True,
                "common_score": 2,
                "common_score_maximum": 4,
                "elapsed_seconds": float(index + 1),
            },
        }
        for index, question in enumerate(questions, start=1)
    )

    report = operational_comparison_report(
        questions=questions,
        reports=reports,
        model="same-model",
        reasoning="medium",
        skip_web=False,
    )

    assert report["claim_passed"] is True
    assert report["retrieval_quality"]["mcp"]["common_score"] == 8
    assert report["retrieval_quality"]["web"]["common_score"] == 4
    assert report["latency_seconds"]["paired"]["mcp_faster"] == 2
    assert report["latency_seconds"]["mcp"] == {
        "samples": 2,
        "total": 3.0,
        "mean": 1.5,
        "median": 1.5,
        "p90": 1.9,
        "p95": 1.95,
    }


def test_mcp_only_run_is_labelled_as_a_non_comparative_diagnostic() -> None:
    question = OPERATIONAL_V1_QUESTIONS[0]
    report = operational_comparison_report(
        questions=(question,),
        reports=(
            {
                "completed": True,
                "mcp": {
                    "passed": True,
                    "common_score": 4,
                    "common_score_maximum": 4,
                    "elapsed_seconds": 1.0,
                    "evidence": {"complete": True},
                },
            },
        ),
        model="same-model",
        reasoning="medium",
        skip_web=True,
    )

    assert report["comparison_mode"] == "mcp_only_diagnostic"
    assert report["benchmark_id"].endswith("-mcp-only-diagnostic")
    assert report["diagnostic_passed"] is True
    assert report["claim_passed"] is False
    assert report["claim_failures"] == [
        "MCP-only diagnostic cannot establish a comparative claim"
    ]


def test_frozen_operational_report_can_be_rescored_without_new_agent_runs() -> None:
    question = OPERATIONAL_V1_QUESTIONS[0]
    mcp_response = {
        "results": [
            {
                "scenario_id": question.scenario_id,
                "answer": "Retained for inspection, not scored.",
                "source_references": [
                    {
                        "source": "Rules of Civil Procedure Forms",
                        "pinpoint": (
                            "Form 16C — Certificate of Service by Sheriff — "
                            "version 2022-08-01"
                        ),
                    },
                    {
                        "source": "Rules of Civil Procedure Forms",
                        "pinpoint": (
                            "Form 16C — Certificate of Service by Sheriff — "
                            "version 2005-11-01"
                        ),
                    },
                    {
                        "source": "Rules of Civil Procedure",
                        "pinpoint": "Rule 16.09(2)",
                    },
                ],
            }
        ],
        "official_urls": list(question.official_source_urls),
    }
    web_response = {
        "results": [
            {
                "scenario_id": question.scenario_id,
                "answer": "Retained for inspection, not scored.",
                "source_references": [
                    {
                        "source": "Rules of Civil Procedure Forms",
                        "pinpoint": "Form 16C",
                    }
                ],
            }
        ],
        "official_urls": ["https://www.ontario.ca/"],
    }
    frozen = {
        "benchmark_id": "operational-retrieval-v1",
        "execution_run_id": "frozen-run",
        "generated_at": "2026-08-19T00:00:00+00:00",
        "model": "same-model",
        "reasoning": "medium",
        "evaluator": {"version": "older-evaluator"},
        "source_snapshot": {"frozen": True},
        "per_question": [
            {
                "scenario_id": question.scenario_id,
                "completed": True,
                "mcp": {
                    "response": mcp_response,
                    "elapsed_seconds": 1.0,
                    "failures": ["stale scoring failure"],
                    "evidence": {"complete": True},
                },
                "web": {
                    "response": web_response,
                    "elapsed_seconds": 2.0,
                    "failures": ["stale scoring failure"],
                    "valid": True,
                },
                "comparison": {"faster_arm": "mcp"},
            }
        ],
    }

    report = rescore_frozen_operational_report(frozen)

    assert report["benchmark_id"].endswith("-offline-rescore")
    assert report["execution_run_id"] == "frozen-run"
    assert report["generated_under_evaluator"] == "older-evaluator"
    assert report["scored_under_evaluator"] == "operational-retrieval-v1.4"
    assert report["source_snapshot"] == {"frozen": True}
    assert report["per_question"][0]["mcp"]["common_score"] == 4
    assert report["per_question"][0]["mcp"]["passed"] is True
    assert report["retrieval_quality"]["paired_score"]["mcp_higher"] == 1
