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


def test_rule_32_property_inspection_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "When may the court order inspection of real or personal property, "
        "authorize entry, temporary possession, measuring, samples or tests, "
        "set terms and compensation, or dispense with notice?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.property-inspection-order",
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-32.01"
    }
    groups = packet.propositions
    propositions = (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )
    assert {proposition.proposition_id for proposition in propositions} == {
        "proposition.property-inspection-needs-proper-determination-necessity",
        "proposition.property-inspection-order-may-authorize-entry-and-testing",
        "proposition.property-inspection-order-specifies-arrangements-and-just-terms",
        "proposition.property-inspection-ordinarily-requires-possession-holder-notice",
    }
    text = " ".join(proposition.statement for proposition in propositions).casefold()
    assert "necessary for the proper determination" in text
    assert "temporary possession" in text
    assert "samples" in text and "tests or experiments" in text
    assert "time, place, and manner" in text
    assert "payment of compensation" in text
    assert "serious consequences" in text
    assert "other sufficient reason" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_32_journey_carries_discovery_use_context(
    ontario_registry: Path,
) -> None:
    inspection = "issue.property-inspection-order"
    undertaking = "issue.deemed-undertaking-discovery-use"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, inspection, max_depth=1)

    assert {inspection, undertaking} == {room.issue.issue_id for room in journey.rooms}
    assert {(inspection, PalaceRelation.AFFECTS, undertaking)} == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-32.01",
        "provision.rules-30.1.01-1-and-2",
        "provision.rules-30.1.01-3",
        "provision.rules-30.1.01-4-to-7",
        "provision.rules-30.1.01-8",
    } == {provision.provision_id for provision in journey.provisions}


def test_rule_32_live_provision_is_confirmable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("32")
        confirmation = confirm_rule(registry, "32.01")

    assert len(group.provisions) == 1
    assert confirmation.issue_ids == ("issue.property-inspection-order",)
    assert confirmation.propositions.governing
    assert confirmation.propositions.exception
