from __future__ import annotations

import json
from itertools import batched
from pathlib import Path
from typing import Any

import pytest

from agent_checks.codex import McpResult, _completed_tools
from agent_checks.lawyer_research_benchmark import (
    lawyer_research_mcp_evidence,
    score_lawyer_research,
)
from agent_checks.lawyer_research_holdout import (
    HOLDOUT_CASE_IDS,
    HOLDOUT_SCENARIOS,
    expected_holdout,
    holdout_report,
    rescore_frozen_holdout_report,
)
from agent_checks.retrieval_evidence import (
    evidence_call_coverage,
    evidence_retrieval_report,
)
from agent_checks.typed_mcp_results import McpEvidenceError
from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue,
    get_authority,
    search_palace,
)


def test_holdout_oracle_accepts_its_exact_official_sources() -> None:
    expected = expected_holdout()
    response = {
        "results": [
            {
                "scenario_id": scenario.scenario_id,
                "answer": "Generated prose is retained but is not scored.",
                "source_references": [
                    {"source": reference.source, "pinpoint": reference.pinpoint}
                    for reference in expected.common.results[
                        scenario.scenario_id
                    ].source_references
                ],
            }
            for scenario in HOLDOUT_SCENARIOS
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_lawyer_research(response, expected)

    assert score.points == score.maximum
    assert not score.failures
    assert score.required_references_found == score.required_references_total


def test_holdout_oracle_accepts_answer_bearing_equivalents_and_comparators() -> None:
    references = {
        "central-south-short-motion-package": (
            ("Consolidated Practice Direction for the Central South Region", "129"),
            ("Consolidated Practice Direction for the Central South Region", "131"),
            ("Consolidated Practice Direction for the Central South Region", "132"),
            ("Consolidated Practice Direction for the Central South Region", "149"),
            ("Consolidated Practice Direction for the Central South Region", "134"),
        ),
        "simplified-procedure-discovery-boundaries": (
            ("Rules of Civil Procedure", "76.03"),
            ("Rules of Civil Procedure", "76.04"),
            ("Rules of Civil Procedure", "30.03"),
            ("Rules of Civil Procedure", "31.05.1"),
            ("Rules of Civil Procedure", "35.01"),
            ("Rules of Civil Procedure", "39.02"),
            ("Rules of Civil Procedure", "39.03"),
        ),
        "southwest-special-appointment": (
            ("Consolidated Practice Direction for the Southwest Region", "20-26"),
            ("Consolidated Practice Direction for the Southwest Region", "36-37"),
            ("Consolidated Practice Direction for the Southwest Region", "38-40"),
            ("Consolidated Practice Direction for the Southwest Region", "32"),
            ("Consolidated Practice Direction for the Southwest Region", "33"),
            ("Rules of Civil Procedure", "37.10.1"),
            ("Rules of Civil Procedure", "4.05.3"),
            ("Consolidated Civil Provincial Practice Direction", "23"),
            ("Consolidated Civil Provincial Practice Direction", "26"),
            ("Consolidated Civil Provincial Practice Direction", "28"),
            ("Consolidated Civil Provincial Practice Direction", "29"),
            ("Consolidated Civil Provincial Practice Direction", "31"),
            ("Consolidated Civil Provincial Practice Direction", "37"),
        ),
    }

    for case_id, actual in references.items():
        expected = expected_holdout((case_id,))
        response = {
            "results": [
                {
                    "scenario_id": case_id,
                    "answer": "Generated prose is not scored.",
                    "source_references": [
                        {"source": source, "pinpoint": pinpoint}
                        for source, pinpoint in actual
                    ],
                }
            ],
            "official_urls": list(expected.common.required_official_urls),
        }

        score = score_lawyer_research(response, expected)

        assert score.points == score.maximum
        assert not score.failures


def test_holdout_required_records_are_publicly_retrievable(
    ontario_registry: Path,
) -> None:
    expected = expected_holdout()

    with Registry.open(ontario_registry) as registry:
        provision_ids_by_authority: dict[str, list[str]] = {}
        for provision_id in expected.required_provision_ids:
            authority_id = registry.provision(provision_id).authority_id
            provision_ids_by_authority.setdefault(authority_id, []).append(provision_id)
        results = tuple(
            McpResult(
                get_authority(
                    registry,
                    authority_id,
                    provision_ids=tuple(provision_ids),
                ).model_dump(mode="json"),
                call_index=index,
            )
            for index, (authority_id, provision_ids) in enumerate(
                (
                    (authority_id, chunk)
                    for authority_id, provision_ids in provision_ids_by_authority.items()
                    for chunk in batched(provision_ids, 20)
                ),
                start=1,
            )
        )

    evidence = lawyer_research_mcp_evidence(expected, results)

    assert evidence["complete"] is True
    assert evidence["required_records_found"] == evidence["required_records_total"]
    assert evidence["retrieval_path"]["tool_calls_to_discovery_complete"] == len(
        results
    )
    assert evidence["retrieval_path"]["tool_calls_to_evidence_complete"] == len(results)
    inventory = evidence["retrieval_path"]["typed_records_returned"]
    assert inventory["by_kind"]["provision"] >= len(
        expected.required_provision_ids
    )
    assert inventory["by_kind"]["authority"] >= len(
        expected.required_authority_ids
    )


def test_retrieval_path_counts_returned_source_records_as_evidence(
    ontario_registry: Path,
) -> None:
    case_id = "simplified-procedure-discovery-boundaries"
    expected = expected_holdout((case_id,))
    scenario = next(item for item in HOLDOUT_SCENARIOS if item.scenario_id == case_id)

    with Registry.open(ontario_registry) as registry:
        search = search_palace(registry, scenario.question, limit=5)
        grounding = get_authority(
            registry,
            "authority.rules-of-civil-procedure",
            provision_ids=("provision.rules-76.03", "provision.rules-76.04"),
        )
    evidence = lawyer_research_mcp_evidence(
        expected,
        (
            McpResult(
                search.model_dump(mode="json"),
                call_index=1,
            ),
            McpResult(
                grounding.model_dump(mode="json"),
                call_index=2,
            ),
        ),
    )

    path = evidence["retrieval_path"]
    assert evidence["complete"] is True
    assert path["first_search_required_recall"]["required"] == 3
    assert path["first_search_required_recall"]["found"] == 3
    assert path["required_records_in_first_five"]["found"] == 3
    assert path["tool_calls_to_discovery_complete"] == 1
    assert path["tool_calls_to_evidence_complete"] == 1
    assert path["typed_records_returned"]["total"] > 3


def test_retrieval_path_separates_discovery_from_returned_evidence(
    ontario_registry: Path,
) -> None:
    form_id = "form.notice-of-motion-37a"
    with Registry.open(ontario_registry) as registry:
        search = search_palace(registry, "notice of motion form 37a", limit=5)
        stripped_hits = tuple(
            hit.model_copy(
                update={
                    "forms": tuple(
                        form for form in hit.forms if form.form_id != form_id
                    )
                }
            )
            for hit in search.hits
        )
        search_without_form = search.model_copy(update={"hits": stripped_hits})
        exploration = explore_issue(
            registry,
            "issue.motion-notice-and-required-content",
        )

    report = evidence_retrieval_report(
        (
            McpResult(search_without_form.model_dump(mode="json"), call_index=1),
            McpResult(exploration.model_dump(mode="json"), call_index=2),
        ),
        required_provision_ids=frozenset(),
        required_authority_ids=frozenset(),
        required_form_ids=frozenset((form_id,)),
    )

    path = report["retrieval_path"]
    assert report["complete"] is True
    assert path["first_search_required_recall"]["found"] == 1
    assert path["tool_calls_to_discovery_complete"] == 1
    assert path["tool_calls_to_evidence_complete"] == 2


@pytest.mark.parametrize("reference", ("22.02", "small claims 19"))
def test_rule_navigation_is_discovery_until_its_text_is_retrieved(
    ontario_registry: Path,
    reference: str,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmation = confirm_rule(registry, reference)
        heading = (
            confirmation.rule_navigation.choices[0]
            if confirmation.rule_navigation is not None
            else confirmation.nearby_rules[0]
        )
        excerpt = get_authority(
            registry,
            confirmation.authority.authority_id,
            provision_ids=(heading.provision_id,),
        )

    first_call = McpResult(confirmation.model_dump(mode="json"), call_index=1)
    coverage = evidence_call_coverage(
        (first_call,),
        required_provision_ids=frozenset((heading.provision_id,)),
        required_authority_ids=frozenset(),
    )
    assert heading.provision_id not in coverage.observed_provision_ids
    report = evidence_retrieval_report(
        (first_call, McpResult(excerpt.model_dump(mode="json"), call_index=2)),
        required_provision_ids=frozenset((heading.provision_id,)),
        required_authority_ids=frozenset(),
    )
    assert report["complete"] is True
    assert report["retrieval_path"]["tool_calls_to_discovery_complete"] == 1
    assert report["retrieval_path"]["tool_calls_to_evidence_complete"] == 2


def test_authority_metadata_search_counts_as_returned_metadata(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, "Courts of Justice Act", limit=1)
    # Isolate metadata to verify it supplies no provision text or implied evidence.
    result = result.model_copy(
        update={"hits": (), "source_hits": (), "grounded_sources": ()}
    )
    authority_id = result.authority_hits[0].authority.authority_id
    report = evidence_retrieval_report(
        (McpResult(result.model_dump(mode="json"), call_index=1),),
        required_provision_ids=frozenset(),
        required_authority_ids=frozenset((authority_id,)),
    )
    path = report["retrieval_path"]
    assert report["complete"] is True
    assert path["first_search_required_recall"]["found"] == 1
    assert path["best_required_record_rank"][authority_id] == 1
    assert path["tool_calls_to_evidence_complete"] == 1
    assert path["typed_records_returned"]["by_kind"]["authority"] == 1
    assert path["typed_records_returned"]["by_kind"]["provision"] == 0


def test_search_returns_typed_evidence_for_grounded_source_references(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        search = search_palace(
            registry,
            "simplified procedure discovery boundaries",
            limit=5,
        )
    reference = search.hits[0].source_references[0]
    search_without_source_records = search.model_copy(update={"source_hits": ()})

    report = evidence_retrieval_report(
        (
            McpResult(
                search_without_source_records.model_dump(mode="json"),
                call_index=1,
            ),
        ),
        required_provision_ids=frozenset(reference.provision_ids),
        required_authority_ids=frozenset((reference.authority_id,)),
    )

    path = report["retrieval_path"]
    assert report["complete"] is True
    assert path["tool_calls_to_discovery_complete"] == 1
    assert path["tool_calls_to_evidence_complete"] == 1
    assert path["typed_records_returned"]["by_kind"]["authority"] >= 1
    assert path["typed_records_returned"]["by_kind"]["provision"] >= 1


def test_retrieval_evidence_rejects_malformed_completed_tool_trace(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounding = get_authority(
            registry,
            "authority.rules-of-civil-procedure",
            provision_ids=("provision.rules-1.01",),
        )
    for malformed_result in (
        {},
        {"structured_content": grounding.model_dump(mode="json")},
    ):
        output = "\n".join(
            json.dumps(event)
            for event in (
                {
                    "type": "item.completed",
                    "item": {
                        "type": "mcp_tool_call",
                        "server": "ontario",
                        "tool": "search_palace",
                        "status": "completed",
                        "result": malformed_result,
                    },
                },
                {
                    "type": "item.completed",
                    "item": {
                        "type": "mcp_tool_call",
                        "server": "ontario",
                        "tool": "get_authority",
                        "status": "completed",
                        "result": {
                            "structured_content": grounding.model_dump(mode="json")
                        },
                    },
                },
            )
        )
        calls, failed_calls, results = _completed_tools(output)

        assert calls == ("ontario.search_palace", "ontario.get_authority")
        assert not failed_calls
        assert len(results) == 2
        assert results[0].tool_name == "ontario.search_palace"
        with pytest.raises(
            McpEvidenceError,
            match="malformed MCP structured result at call 1",
        ):
            evidence_retrieval_report(
                results,
                required_provision_ids=frozenset(("provision.rules-1.01",)),
                required_authority_ids=frozenset(
                    ("authority.rules-of-civil-procedure",)
                ),
            )


def test_retrieval_evidence_rejects_malformed_or_unexpected_tool_identity(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        search = search_palace(registry, "rule 1.01", limit=1)

    for server, tool, expected_call in (
        ("ontario", None, "malformed_mcp_tool_call"),
        (None, "search_palace", "malformed_mcp_tool_call"),
        ("other", "search_palace", "other.search_palace"),
        (
            "ontario",
            "analyze_ontario_civil_procedure",
            "ontario.analyze_ontario_civil_procedure",
        ),
    ):
        output = json.dumps(
            {
                "type": "item.completed",
                "item": {
                    "type": "mcp_tool_call",
                    "server": server,
                    "tool": tool,
                    "status": "completed",
                    "result": {
                        "structured_content": search.model_dump(mode="json")
                    },
                },
            }
        )
        calls, failed_calls, results = _completed_tools(output)

        assert calls == (expected_call,)
        assert not failed_calls
        assert len(results) == 1
        with pytest.raises(
            McpEvidenceError,
            match="malformed MCP structured result at call 1",
        ):
            evidence_retrieval_report(
                results,
                required_provision_ids=frozenset(),
                required_authority_ids=frozenset(),
            )


def test_retrieval_evidence_strictly_validates_json_primitive_types(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        search = search_palace(registry, "rule 1.01", limit=1)

    for field, malformed_value in (
        ("requested_limit", "1"),
        ("requested_limit", True),
        ("limit_capped", "false"),
    ):
        payload = search.model_dump(mode="json")
        payload[field] = malformed_value

        with pytest.raises(McpEvidenceError):
            evidence_retrieval_report(
                (
                    McpResult(
                        payload,
                        call_index=1,
                        tool_name="ontario.search_palace",
                    ),
                ),
                required_provision_ids=frozenset(),
                required_authority_ids=frozenset(),
            )


def test_recursive_parent_evidence_is_independent_of_public_retrieval_route(
    ontario_registry: Path,
) -> None:
    authority_id = "authority.rules-of-civil-procedure"
    root_id = "provision.rules-1.01"
    subrule_id = f"{root_id}.subrule-2"
    clause_id = f"{subrule_id}.clause-c"
    child_id = f"{clause_id}.subclause-iii"

    with Registry.open(ontario_registry) as registry:
        search = search_palace(registry, "rule 1.01 (2) (c) (iii)", limit=5)
        confirmation = confirm_rule(registry, "rule 1.01 (2) (c) (iii)")
        authority = get_authority(
            registry,
            authority_id,
            provision_ids=(child_id,),
        )
        child_text = registry.provision(child_id).text

    # A grounded ancestor can supply the exact wording instead of a direct hit.
    searched = (
        *(hit.provision for hit in search.source_hits),
        *(
            provision
            for source in search.grounded_sources
            for provision in source.provisions
        ),
    )
    assert child_text is not None
    assert any(child_text in (provision.text or "") for provision in searched)
    for result in (search, confirmation, authority):
        mcp_results = (McpResult(result.model_dump(mode="json"), call_index=1),)
        coverage = evidence_call_coverage(
            mcp_results,
            required_provision_ids=frozenset((root_id,)),
            required_authority_ids=frozenset((authority_id,)),
        )
        report = evidence_retrieval_report(
            mcp_results,
            required_provision_ids=frozenset((root_id,)),
            required_authority_ids=frozenset((authority_id,)),
        )

        assert coverage.complete is True
        assert report["complete"] is True
        path = report["retrieval_path"]
        assert isinstance(path, dict)
        assert path["tool_calls_to_discovery_complete"] == 1
        assert path["tool_calls_to_evidence_complete"] == 1

    for result in (confirmation, authority):
        coverage = evidence_call_coverage(
            (McpResult(result.model_dump(mode="json")),),
            required_provision_ids=frozenset(),
            required_authority_ids=frozenset(),
        )

        assert {root_id, subrule_id, clause_id, child_id} <= (
            coverage.observed_provision_ids
        )


def test_holdout_report_records_provenance_and_path_measurements() -> None:
    case_id = HOLDOUT_CASE_IDS[0]
    expected = expected_holdout((case_id,))
    response: dict[str, Any] = {
        "results": [
            {
                "scenario_id": case_id,
                "answer": "Not scored.",
                "source_references": [
                    {"source": reference.source, "pinpoint": reference.pinpoint}
                    for reference in expected.common.results[case_id].source_references
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }
    score = score_lawyer_research(response, expected)
    evidence = {
        "complete": True,
        "required_records_found": 3,
        "required_records_total": 3,
        "missing_record_ids": [],
        "retrieval_path": {
            "first_search_required_recall": {"found": 2, "required": 3, "rate": 0.6667},
            "best_required_record_rank": {
                "authority.test": 1,
                "provision.test-a": 1,
                "provision.test-b": None,
            },
            "required_records_in_first_five": {
                "found": 2,
                "required": 3,
                "rate": 0.6667,
            },
            "tool_calls_to_discovery_complete": 1,
            "tool_calls_to_evidence_complete": 2,
            "typed_records_returned": {
                "total": 9,
                "by_kind": {
                    "authority": 1,
                    "form": 0,
                    "issue": 2,
                    "premise": 0,
                    "proposition": 3,
                    "provision": 3,
                },
            },
        },
    }
    raw_report = {
        "completed": True,
        "source_snapshot": {"rules_catalog_sha256": "a" * 64},
        "mcp": {
            "passed": True,
            "common_score": score.maximum,
            "common_score_maximum": score.maximum,
            "elapsed_seconds": 10.0,
            "failed_tool_calls": [],
            "response": response,
            "exact_pinpoint_recall": {"found": 2, "required": 2, "rate": 1.0},
            "final_source_identity_recall": {
                "found": 1,
                "required": 1,
                "rate": 1.0,
            },
            "evidence": evidence,
        },
        "web": {
            "passed": False,
            "valid": True,
            "common_score": score.maximum - 1,
            "common_score_maximum": score.maximum,
            "elapsed_seconds": 20.0,
            "failed_tool_calls": [],
            "response": {"results": [], "official_urls": []},
            "exact_pinpoint_recall": {"found": 1, "required": 2, "rate": 0.5},
            "final_source_identity_recall": {
                "found": 1,
                "required": 1,
                "rate": 1.0,
            },
        },
    }

    report = holdout_report(
        model="same-model",
        reasoning="medium",
        reports=(raw_report,),
        case_ids=(case_id,),
    )

    assert report["claim_passed"] is True
    assert len(report["execution_run_id"]) == 32
    assert len(report["response_sha256"]) == 64
    assert report["generated_under_evaluator"] == "v13"
    assert report["generated_at"] == report["scored_at"]
    assert report["mcp_retrieval_path"]["first_search_required_recall"] == {
        "found": 2,
        "required": 3,
        "rate": 0.6667,
    }
    assert (
        report["mcp_retrieval_path"]["tool_calls_to_discovery_complete"]["median"]
        == 1
    )
    assert (
        report["mcp_retrieval_path"]["tool_calls_to_evidence_complete"]["median"] == 2
    )
    assert report["mcp_retrieval_path"]["typed_records_returned_total"]["total"] == 9
    assert (
        report["mcp_retrieval_path"]["evidence_to_final_pinpoint_transfer"]["rate"]
        == 1.0
    )


def test_fresh_holdout_artifact_can_be_rescored_without_another_agent_run() -> None:
    case_id = "central-south-short-motion-package"
    expected = expected_holdout((case_id,))
    response = {
        "results": [
            {
                "scenario_id": case_id,
                "answer": "Not scored.",
                "source_references": [
                    {
                        "source": reference.source,
                        "pinpoint": (
                            "149" if reference.pinpoint == "133" else reference.pinpoint
                        ),
                    }
                    for reference in expected.common.results[case_id].source_references
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }
    frozen = {
        "benchmark_id": "holdout-before-oracle-review",
        "oracle_sha256": "old-oracle",
        "execution_run_id": "fresh-execution-id",
        "generated_under_evaluator": "v11",
        "generated_at": "2026-08-18T12:00:00+00:00",
        "model": "same-model",
        "reasoning": "medium",
        "source_snapshots": {case_id: {"rules_catalog_sha256": "a" * 64}},
        "per_question": [
            {
                "scenario_id": case_id,
                "completed": True,
                "mcp": {
                    "elapsed_seconds": 1.0,
                    "failures": ["old scoring failure"],
                    "failed_tool_calls": [],
                    "response": response,
                    "evidence": {
                        "complete": True,
                        "required_records_found": 3,
                        "required_records_total": 3,
                        "missing_record_ids": [],
                        "retrieval_path": {
                            "first_search_required_recall": {
                                "found": 3,
                                "required": 3,
                                "rate": 1.0,
                            },
                            "best_required_record_rank": {
                                "authority.test": 1,
                                "provision.test-a": 1,
                                "provision.test-b": 2,
                            },
                            "required_records_in_first_five": {
                                "found": 3,
                                "required": 3,
                                "rate": 1.0,
                            },
                            "tool_calls_to_evidence_complete": 1,
                            "records_exposed_total": 6,
                        },
                    },
                },
                "web": {
                    "elapsed_seconds": 2.0,
                    "failures": [],
                    "valid": True,
                    "failed_tool_calls": [],
                    "response": {"results": [], "official_urls": []},
                },
            }
        ],
    }

    report = rescore_frozen_holdout_report(frozen)

    assert report["benchmark_id"].endswith("-offline-rescore")
    assert report["execution_run_id"] == "fresh-execution-id"
    assert report["generated_at"] == "2026-08-18T12:00:00+00:00"
    assert report["scored_at"] != report["generated_at"]
    assert report["generated_under_evaluator"] == "v11"
    assert report["scored_under_evaluator"] == "v13"
    assert report["rescore_of"]["tool_trace_available"] is True
    # Official URLs are diagnostics, so full credit is the five pinpoints plus selection.
    quality = report["retrieval_quality"]["mcp"]
    assert quality["common_score"] == quality["common_score_maximum"] == 6
    assert report["claim_passed"] is True
