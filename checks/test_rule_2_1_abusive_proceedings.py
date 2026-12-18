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

RULE_2_1_ROOMS = {
    "issue.facially-frivolous-vexatious-or-abusive-proceedings": {"2.1.01"},
    "issue.facially-frivolous-vexatious-or-abusive-motions": {"2.1.02"},
}


def test_rule_2_1_packets_ground_summary_screening_without_form_records(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_2_1_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 2.1 summary screening",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_2_1_ROOMS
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
        for proposition in packet.propositions.governing
    ).casefold()
    assert "appears on its face" in statements
    assert "automatically stayed" in statements
    assert "15 days after notice" in statements
    assert "no longer than 10 pages" in statements
    assert "without further notice" in statements
    assert "except the automatic-stay subrule" in statements
    assert "further motions" in statements
    assert "without leave" in statements


def test_rule_2_1_journey_connects_proceeding_and_motion_screening(
    ontario_registry: Path,
) -> None:
    proceeding = "issue.facially-frivolous-vexatious-or-abusive-proceedings"
    motion = "issue.facially-frivolous-vexatious-or-abusive-motions"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, proceeding, max_depth=1)

    assert {proceeding, motion} <= {room.issue.issue_id for room in journey.rooms}
    assert (
        proceeding,
        PalaceRelation.ALTERNATIVE_TO,
        motion,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_every_live_rule_2_1_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("2.1")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(group.provisions) == 2
    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
