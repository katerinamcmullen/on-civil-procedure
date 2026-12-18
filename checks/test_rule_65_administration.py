from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_65_ROOMS = {
    "issue.administration-proceeding-availability-and-accounts": {"65.01"},
    "issue.administration-reference-winding-up-and-funds": {"65.02"},
}


def test_rule_65_packets_ground_availability_and_reference(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_65_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 65 administration proceeding",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_65_ROOMS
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
    assert "cannot otherwise be properly determined" in statements
    assert "proper statement of accounts" in statements
    assert "must direct a reference" in statements
    assert "one year after death" in statements
    assert "paid into court" in statements


def test_rule_65_journey_reaches_existing_reference_routes(
    ontario_registry: Path,
) -> None:
    entry = "issue.administration-proceeding-availability-and-accounts"
    reference = "issue.administration-reference-winding-up-and-funds"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, entry, max_depth=2)

    assert {
        entry,
        reference,
        "issue.directing-a-reference",
        "issue.reference-claims-and-accounts",
        "issue.reference-payments",
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (entry, PalaceRelation.PREREQUISITE_FOR, reference),
        (reference, PalaceRelation.AFFECTS, "issue.directing-a-reference"),
        (reference, PalaceRelation.AFFECTS, "issue.reference-claims-and-accounts"),
        (reference, PalaceRelation.AFFECTS, "issue.reference-payments"),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_every_live_rule_65_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_65_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("65").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live
