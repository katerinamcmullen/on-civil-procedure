from __future__ import annotations

from itertools import batched
from pathlib import Path
from typing import Any

from agent_checks.codex import McpResult
from agent_checks.operational_question_corpus_v2 import OPERATIONAL_V2_QUESTIONS
from agent_checks.operational_research_benchmark import (
    assemble_operational_comparison_report,
    operational_mcp_evidence,
    operational_mcp_failures,
    score_operational_research,
)
from agent_checks.operational_research_benchmark_v2 import (
    expected_operational_v2_benchmark,
    operational_v2_comparison,
    operational_v2_evaluator_metadata,
    operational_v2_questions,
)
from agent_checks.source_snapshots import FEES_CONTENT_SHA256
from ontario_civil_procedure import (
    Registry,
    explore_issue,
    get_authority,
    search_palace,
)


def test_operational_v2_oracle_is_verified_public_registry_evidence(
    ontario_registry: Path,
) -> None:
    expected = expected_operational_v2_benchmark()

    with Registry.open(ontario_registry) as registry:
        by_authority: dict[str, list[str]] = {}
        for provision_id in expected.required_provision_ids:
            provision = registry.provision(provision_id)
            assert provision.verification_status.value == "verified"
            assert provision.text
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
        form_results = tuple(
            McpResult(
                explore_issue(
                    registry,
                    registry.form(form_id).issue_ids[0],
                ).model_dump(mode="json")
            )
            for form_id in expected.required_form_ids
        )

    assert not operational_mcp_failures({}, expected, (*results, *form_results))
    evidence = operational_mcp_evidence(expected, (*results, *form_results))
    assert evidence["complete"] is True
    assert evidence["required_records_found"] == evidence["required_records_total"]


def test_operational_v2_score_accepts_the_reviewed_exact_sources() -> None:
    expected = expected_operational_v2_benchmark()
    response: dict[str, Any] = {
        "results": [
            {
                "scenario_id": scenario_id,
                "answer": "Answer prose is retained for human review.",
                "source_references": [
                    {"source": reference.source, "pinpoint": reference.pinpoint}
                    for reference in result.source_references
                ],
            }
            for scenario_id, result in expected.common.results.items()
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_operational_research(response, expected)

    assert score.points == score.maximum
    assert not score.failures
    assert score.required_references_found == score.required_references_total


def test_operational_form_evidence_accepts_the_typed_public_form(
    ontario_registry: Path,
) -> None:
    expected = expected_operational_v2_benchmark(("form-37a-motion-notice",))
    with Registry.open(ontario_registry) as registry:
        search = search_palace(registry, "notice of motion form 37A", limit=5)

    results = (McpResult(search.model_dump(mode="json")),)

    assert not operational_mcp_failures({}, expected, results)
    assert operational_mcp_evidence(expected, results)["complete"] is True


def test_operational_v2_questions_have_accepted_official_source_snapshots() -> None:
    for question in OPERATIONAL_V2_QUESTIONS:
        comparison = operational_v2_comparison(question.scenario_id)
        assert comparison.oracle_sha256
        assert comparison.evaluator is not None

    assert operational_v2_evaluator_metadata()["version"] == (
        "operational-retrieval-v2.7"
    )
    assert len(operational_v2_evaluator_metadata()["retrieval_source_sha256"]) == 64
    fees = operational_v2_comparison("fee-file-defence")
    for prompt in (fees.mcp_prompt(), fees.web_prompt()):
        assert "Cite only the official sections needed for the answer" in prompt
        assert "each distinct requirement in the question" not in prompt
    assert fees.fees_content_sha256 == FEES_CONTENT_SHA256
    assert all(
        snapshot.url != "https://www.ontario.ca/laws/regulation/920293"
        for snapshot in fees.official_page_snapshots
    )


def test_operational_report_classifies_actionable_failure_causes() -> None:
    questions = operational_v2_questions(("form-4a-action-heading",))
    report = assemble_operational_comparison_report(
        questions=questions,
        reports=(
            {
                "completed": True,
                "mcp_release": {
                    "release_id": "release.test",
                    "release_digest": "a" * 64,
                    "registry_logical_digest": "b" * 64,
                },
                "mcp": {
                    "passed": False,
                    "failures": [
                        "MCP results did not expose required provisions: provision.missing"
                    ],
                    "evidence": {"complete": False},
                },
                "web": {
                    "passed": False,
                    "valid": True,
                    "failures": [
                        "missing official source identity https://example.test"
                    ],
                },
            },
        ),
        model="same-model",
        reasoning="medium",
        skip_web=False,
        benchmark_version="test-operational",
        question_corpus="test-corpus",
        evaluator={"version": "test"},
        source_snapshot={"frozen": True},
    )

    assert report["failure_classification"]["counts"] == {
        "corpus": 0,
        "retrieval": 1,
        "model_use": 0,
        "citation_output": 1,
    }
    assert report["mcp_release"]["release_id"] == "release.test"


def test_operational_report_distinguishes_source_drift_from_fetch_failure() -> None:
    questions = operational_v2_questions(("form-4a-action-heading",))
    common = {
        "questions": questions,
        "model": "same-model",
        "reasoning": "medium",
        "skip_web": False,
        "benchmark_version": "test-operational",
        "question_corpus": "test-corpus",
        "evaluator": {"version": "test"},
        "source_snapshot": {"frozen": True},
    }

    drift = assemble_operational_comparison_report(
        reports=(
            {
                "completed": False,
                "source_preflight_error": "accepted source changed",
                "source_preflight_kind": "snapshot_drift",
            },
        ),
        **common,
    )
    fetch = assemble_operational_comparison_report(
        reports=(
            {
                "completed": False,
                "source_preflight_error": "official source timed out",
                "source_preflight_kind": "fetch_error",
            },
        ),
        **common,
    )
    structure_drift = assemble_operational_comparison_report(
        reports=(
            {
                "completed": False,
                "source_preflight_error": "official source structure changed",
                "source_preflight_kind": "source_structure_drift",
            },
        ),
        **common,
    )

    assert drift["failure_classification"]["counts"]["corpus"] == 1
    assert structure_drift["failure_classification"]["counts"]["corpus"] == 1
    assert fetch["failure_classification"]["counts"]["model_use"] == 1
