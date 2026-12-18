from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_23_FOUNDATION_ROOMS = {
    "issue.plaintiff-discontinuance-routes-and-disability-leave": {
        "7.07.1",
        "23.01",
    },
    "issue.counterclaim-election-after-action-discontinuance": {
        "23.02",
        "24.03",
    },
    "issue.crossclaim-and-third-party-effect-after-action-discontinuance": {"23.03"},
}


def test_rule_23_foundation_packets_preserve_discontinuance_and_related_claims(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_23_FOUNDATION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="discontinuance and related claim consequences",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_23_FOUNDATION_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "all or part of an action against any defendant" in statements
    assert "before pleadings close" in statements
    assert "after pleadings close with court leave" in statements
    assert "filing every party's consent" in statements
    assert "party under disability only with leave of a judge" in statements
    assert "election to proceed within thirty days" in statements
    assert "deemed discontinued without costs" in statements
    assert "defendant's crossclaim or third party claim" in statements
    assert "crossclaim against a discontinued defendant" in statements
    assert "unless the court orders otherwise" in statements
    assert "not a defence to a later action" in statements


def test_rule_23_foundation_journey_connects_discontinuance_and_claim_forks(
    ontario_registry: Path,
) -> None:
    discontinuance = "issue.plaintiff-discontinuance-routes-and-disability-leave"
    counterclaim = "issue.counterclaim-election-after-action-discontinuance"
    other_claims = "issue.crossclaim-and-third-party-effect-after-action-discontinuance"
    disability = "issue.judge-leave-for-default-or-discontinuance-under-disability"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(
            registry,
            discontinuance,
            max_depth=1,
        )

    assert {discontinuance, counterclaim, other_claims, disability} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (
        discontinuance,
        PalaceRelation.PREREQUISITE_FOR,
        counterclaim,
    ) in edges
    assert (
        discontinuance,
        PalaceRelation.AFFECTS,
        other_claims,
    ) in edges
    assert (discontinuance, PalaceRelation.AFFECTS, disability) in edges


def test_rule_23_foundation_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"23.01", "23.02", "23.03"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
