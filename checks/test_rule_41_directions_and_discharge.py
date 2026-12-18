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


def test_rule_41_directions_and_discharge_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Does a receiver seek directions from a judge or the referee after a "
        "conduct reference, and what order is required to discharge the receiver?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.receiver-directions-and-discharge",
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-41.05",
        "provision.rules-41.06",
    }
    assert {item.proposition_id for item in packet.propositions.governing} == {
        "proposition.receiver-directions-forum-depends-on-conduct-reference",
        "proposition.receiver-discharge-requires-judge-order",
    }
    text = " ".join(item.statement for item in packet.propositions.governing).casefold()
    assert "motion must be made to the referee" in text
    assert "only by a judge's order" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_receiver_lifecycle_traverses_reference_and_enforcement_context(
    ontario_registry: Path,
) -> None:
    route = "issue.receiver-definition-and-appointment-route"
    order = "issue.receiver-appointment-order-and-reference"
    directions = "issue.receiver-directions-and-discharge"
    reference = "issue.directing-a-reference"
    appointment = "issue.reference-guardian-or-receiver"
    motions = "issue.motions-and-reports-on-a-reference"
    issued_order = "issue.order-issuance-and-delivery"
    enforcement = "issue.seizure-and-sale-sheriff-validation"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, route, max_depth=2)

    assert {
        route,
        order,
        directions,
        reference,
        appointment,
        motions,
        issued_order,
        enforcement,
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (route, PalaceRelation.PREREQUISITE_FOR, order),
        (order, PalaceRelation.PREREQUISITE_FOR, directions),
        (order, PalaceRelation.AFFECTS, reference),
        (order, PalaceRelation.AFFECTS, appointment),
        (directions, PalaceRelation.AFFECTS, motions),
        (directions, PalaceRelation.AFFECTS, issued_order),
        (directions, PalaceRelation.AFFECTS, enforcement),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-41.01",
        "provision.rules-41.02",
        "provision.rules-41.03",
        "provision.rules-41.04",
        "provision.rules-41.05",
        "provision.rules-41.06",
        "provision.rules-54.01",
        "provision.rules-54.02",
        "provision.rules-54.03",
        "provision.rules-54.04",
        "provision.rules-55.07",
        "provision.rules-59.04",
        "provision.rules-60.07",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_41_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("41")
        live = {
            item.provision_id
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }
        results = tuple(
            confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.provision_id in live
        )

    assert len(live) == 6
    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)
