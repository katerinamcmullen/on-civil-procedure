from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue, search_palace


def test_fourth_opinion_witness_finds_only_the_statutory_number_limit(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "One side plans to call a fourth opinion witness at trial. Is the "
            "judge's permission required?",
            limit=5,
        )
        room = explore_issue(registry, "issue.opinion-witness-number-limit")

    assert result.hits[0].issue_id == "issue.opinion-witness-number-limit"
    assert {provision.provision_id for provision in room.provisions} == {
        "provision.evidence-act-12"
    }


def test_late_expert_report_does_not_select_the_witness_number_limit(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "An expert report was served late before trial. What report rules "
            "and leave test govern whether the evidence may be admitted?",
            limit=5,
        )

    issue_ids = {hit.issue_id for hit in result.hits}
    assert "issue.expert-reports-and-testimony" in issue_ids
    assert "issue.evidence-requiring-trial-leave" in issue_ids
    assert "issue.opinion-witness-number-limit" not in issue_ids
