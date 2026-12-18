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

RULE_7_LIFECYCLE_ROOMS = {
    "issue.ending-or-substituting-litigation-guardian": {"7.06"},
    "issue.judge-leave-for-default-or-discontinuance-under-disability": {
        "7.07",
        "7.07.1",
        "19.01",
        "23.01",
    },
}


def test_rule_7_guardian_lifecycle_packets_preserve_distinct_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_7_LIFECYCLE_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="later step involving a party under disability",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_7_LIFECYCLE_ROOMS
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
    assert "represented minor who reaches majority" in statements
    assert "move without notice" in statements
    assert "served forthwith on every other party" in statements
    assert "not to be acting in the party's best interests" in statements
    assert "add or remove the party-under-disability" in statements
    assert "noted in default" in statements
    assert "discontinued under rule 23.01" in statements
    assert "only with leave of a judge" in statements
    assert "also on the children's lawyer for a minor" in statements


def test_rule_7_guardian_lifecycle_is_reachable_from_representation_and_appointment(
    ontario_registry: Path,
) -> None:
    representation = "issue.litigation-guardian-representation-duties-and-title"
    leave = "issue.judge-leave-for-default-or-discontinuance-under-disability"
    appointment = "issue.guardian-appointment-order-directions-and-lawyer-status"
    ending = "issue.ending-or-substituting-litigation-guardian"

    with Registry.open(ontario_registry) as registry:
        representation_journey = explore_issue_journey(
            registry,
            representation,
            max_depth=1,
        )
        appointment_journey = explore_issue_journey(
            registry,
            appointment,
            max_depth=1,
        )

    assert {representation, leave} <= {
        room.issue.issue_id for room in representation_journey.rooms
    }
    assert {appointment, ending} <= {
        room.issue.issue_id for room in appointment_journey.rooms
    }
    assert (
        appointment,
        PalaceRelation.PREREQUISITE_FOR,
        ending,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in appointment_journey.edges
    }


def test_rule_7_lifecycle_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"7.06", "7.07", "7.07.1"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
