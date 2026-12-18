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

RULE_11_ROOMS = {
    "issue.party-interest-transfer-or-transmission-stay": {"11.01"},
    "issue.order-to-continue-after-interest-transfer-or-transmission": {"11.02"},
    "issue.failure-to-continue-after-plaintiff-interest-transfer": {"11.03"},
}


def test_rule_11_packets_preserve_stay_continuation_and_delay_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_11_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="transfer or transmission during a proceeding",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_11_ROOMS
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
    assert "assignment, bankruptcy, death, or another means" in statements
    assert "stayed with respect to that party" in statements
    assert "any interested person may file an affidavit" in statements
    assert "on requisition and without notice" in statements
    assert "served forthwith on every other party" in statements
    assert "no order to continue is obtained within a reasonable time" in statements
    assert "move to dismiss the action for delay" in statements
    assert "rules 24.02 to 24.05 applying with necessary modifications" in statements


def test_rule_11_journey_connects_transfer_continuation_and_delay_response(
    ontario_registry: Path,
) -> None:
    transfer = "issue.party-interest-transfer-or-transmission-stay"
    continuation = "issue.order-to-continue-after-interest-transfer-or-transmission"
    delay = "issue.failure-to-continue-after-plaintiff-interest-transfer"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, transfer, max_depth=2)

    assert {transfer, continuation, delay} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (transfer, PalaceRelation.PREREQUISITE_FOR, continuation) in edges
    assert (delay, PalaceRelation.REMEDY_FOR, continuation) in edges


def test_every_live_rule_11_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("11")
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
