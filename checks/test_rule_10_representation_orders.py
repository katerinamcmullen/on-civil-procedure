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

RULE_10_ROOMS = {
    "issue.unascertained-interested-person-representation-order": {"10.01"},
    "issue.represented-nonparty-settlement-approval": {"10.01"},
    "issue.unrepresented-deceased-estate-proceeding-order": {"10.02"},
    "issue.relief-from-representation-order-binding-effect": {"10.03"},
}


def test_rule_10_packets_preserve_appointment_settlement_and_relief_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_10_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="representation and binding effect under Rule 10",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_10_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(not packet.forms for packet in packets.values())

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in packet.propositions.governing
    ).casefold()
    assert "unborn or unascertained" in statements
    assert "cannot readily be ascertained, found, or served" in statements
    assert "binds the represented person or class" in statements
    assert "parties with the same interest assent" in statements
    assert "would cause undue expense or delay" in statements
    assert "continue without anyone representing the estate" in statements
    assert (
        "as though the estate's executor or administrator had been a party"
        in statements
    )
    assert "fraud or non-disclosure of material facts" in statements
    assert "actual interests differed from those represented" in statements
    assert "another sufficient reason" in statements


def test_rule_10_journey_connects_each_binding_route_to_relief(
    ontario_registry: Path,
) -> None:
    representation = "issue.unascertained-interested-person-representation-order"
    settlement = "issue.represented-nonparty-settlement-approval"
    estate = "issue.unrepresented-deceased-estate-proceeding-order"
    relief = "issue.relief-from-representation-order-binding-effect"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, representation, max_depth=2)

    assert {representation, settlement, estate, relief} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (representation, PalaceRelation.PREREQUISITE_FOR, settlement) in edges
    assert (representation, PalaceRelation.PREREQUISITE_FOR, relief) in edges
    assert (estate, PalaceRelation.PREREQUISITE_FOR, relief) in edges


def test_every_live_rule_10_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("10")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    grounded = {
        number
        for number, result in confirmations.items()
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.exception
            or result.propositions.context
        )
    }

    assert len(live) == 3
    assert len(group.provisions) == 3
    assert grounded == live
