from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from agent_checks.retrieval_coverage import (
    RetrievalQuestion,
    collect_retrieval_coverage,
)
from ontario_civil_procedure import Registry, build_release

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def _question(scenario_id: str, question: str) -> RetrievalQuestion:
    return RetrievalQuestion(
        scenario_id=scenario_id,
        source_family="fictional_rules",
        query_form="direct_lookup",
        question=question,
        required_provision_ids=("provision.handbook-2-1",),
        relevant_provision_ids=("provision.handbook-2-1",),
    )


def _overlong_question() -> str:
    return " ".join(f"token{index:02d}" for index in range(65))


def test_coverage_reports_retrieval_and_typed_query_refusal(
    tmp_path: Path,
) -> None:
    release = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(release.directory) as registry:
        report = cast(
            dict[str, Any],
            collect_retrieval_coverage(
                registry,
                (
                    _question("retrieved", "completed round score"),
                    _question("refused", _overlong_question()),
                ),
            ).report(diagnose=True),
        )

    assert report["attempted_questions"] == 2
    assert report["retrieved_questions"] == 1
    assert report["refused_questions"] == 1
    assert report["retrieval_metric_denominator_questions"] == 1
    assert report["refusal_reason_counts"] == {"too_many_tokens": 1}
    assert report["required_record_recall"] == 1.0
    assert report["by_source_family"]["fictional_rules"]["refused_questions"] == 1
    assert report["by_query_form"]["direct_lookup"]["retrieved_questions"] == 1
    retrieved, refused = report["cases"]
    assert retrieved["outcome"] == "retrieved"
    assert refused == {
        "outcome": "refused",
        "scenario_id": "refused",
        "source_family": "fictional_rules",
        "query_form": "direct_lookup",
        "question": _overlong_question(),
        "refusal": {
            "reason": "too_many_tokens",
            "message": "search query cannot exceed 64 unique searchable tokens",
        },
    }


def test_all_refused_coverage_has_null_retrieval_metrics(
    tmp_path: Path,
) -> None:
    release = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(release.directory) as registry:
        report = cast(
            dict[str, Any],
            collect_retrieval_coverage(
                registry,
                (_question("refused", _overlong_question()),),
                measure=True,
            ).report(diagnose=True),
        )

    assert report["attempted_questions"] == 1
    assert report["retrieved_questions"] == 0
    assert report["refused_questions"] == 1
    assert report["complete_questions"] == 0
    assert report["complete_question_rate"] is None
    assert report["required_record_recall"] is None
    assert report["returned_record_relevance"] is None
    assert report["source_hit_relevance"] is None
    assert "performance" not in report


def test_reviewed_containing_record_satisfies_required_child(
    tmp_path: Path,
) -> None:
    release = build_release(FIXTURE, tmp_path / "release")
    required_child = "provision.handbook-2-1-reviewed-child"
    containing_parent = "provision.handbook-2-1"
    question = RetrievalQuestion(
        scenario_id="containing-parent",
        source_family="fictional_rules",
        query_form="direct_lookup",
        question="completed round score",
        required_provision_ids=(required_child,),
        relevant_provision_ids=(required_child,),
        acceptable_evidence_ids=(
            (required_child, frozenset((containing_parent,))),
        ),
    )

    with Registry.open(release.directory) as registry:
        report = cast(
            dict[str, Any],
            collect_retrieval_coverage(registry, (question,)).report(
                diagnose=True
            ),
        )

    assert report["complete_question_rate"] == 1.0
    assert report["required_record_recall"] == 1.0
    case = report["cases"][0]
    assert case["found_required_ids"] == [required_child]
    assert case["missing_required_ids"] == []
    assert case["satisfying_evidence_ids"] == {
        required_child: [containing_parent]
    }
    assert case["required_diagnostics"] == {required_child: "retrieved"}
