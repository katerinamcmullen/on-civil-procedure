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

RULE_66_ROOMS = {
    "issue.partition-proceeding-availability-and-minor-notice": {"66.01"},
    "issue.partition-judgment-and-sale-proceeds": {"66.02", "66.03"},
}


def test_rule_66_packets_ground_partition_routes(ontario_registry: Path) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_66_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 66 partition proceeding",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_66_ROOMS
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
    assert "action or an application" in statements
    assert "notice to the children’s lawyer" in statements
    assert "form prescribed by rule 66.02" in statements
    assert "unless the parties agree otherwise" in statements
    assert "only by a judge's order" in statements


def test_rule_66_sale_proceeds_route_reaches_reference_sale_and_payment(
    ontario_registry: Path,
) -> None:
    entry = "issue.partition-proceeding-availability-and-minor-notice"
    proceeds = "issue.partition-judgment-and-sale-proceeds"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, entry, max_depth=2)

    assert {
        entry,
        proceeds,
        "issue.reference-sales",
        "issue.reference-payments",
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (entry, PalaceRelation.PREREQUISITE_FOR, proceeds),
        (proceeds, PalaceRelation.AFFECTS, "issue.reference-sales"),
        (proceeds, PalaceRelation.AFFECTS, "issue.reference-payments"),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_66_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_66_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("66").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live
