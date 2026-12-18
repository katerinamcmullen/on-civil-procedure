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

RULE_2_ROOMS = {
    "issue.noncompliance-irregularity-and-relief": {"2.01"},
    "issue.attacking-irregularity-and-dispensing-with-compliance": {
        "2.02",
        "2.03",
    },
}


def test_rule_2_packets_ground_irregularity_behavior_without_side_effects(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_2_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 2 non-compliance",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_2_ROOMS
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

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing + packet.propositions.limiting
        )
    ).casefold()
    assert "irregularity, not a nullity" in statements
    assert "only where and as necessary" in statements
    assert "different kind of originating process" in statements
    assert "after a reasonable time" in statements
    assert "took a further step" in statements
    assert "at any time" in statements


def test_rule_2_journey_connects_irregularity_effect_to_attack_limits(
    ontario_registry: Path,
) -> None:
    effect = "issue.noncompliance-irregularity-and-relief"
    attack = "issue.attacking-irregularity-and-dispensing-with-compliance"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, effect, max_depth=1)

    assert {effect, attack} <= {room.issue.issue_id for room in journey.rooms}
    assert (
        effect,
        PalaceRelation.PREREQUISITE_FOR,
        attack,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_every_live_rule_2_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("2")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    grounded = {
        number
        for number, result in confirmations.items()
        if result.issue_ids
        and (result.propositions.governing or result.propositions.limiting)
    }
    assert len(group.provisions) == 3
    assert grounded == {"2.01", "2.02", "2.03"}
