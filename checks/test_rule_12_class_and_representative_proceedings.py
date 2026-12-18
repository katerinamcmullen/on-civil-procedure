from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_12_ROOMS = {
    "issue.class-proceeding-defined-terms-and-title": {"12.01", "12.02"},
    "issue.class-member-discovery-treatment-and-exclusions": {"12.03"},
    "issue.funded-class-proceeding-costs-and-foundation-participation": {"12.04"},
    "issue.class-judgment-settlement-and-certification-directions": {"12.05"},
    "issue.class-proceeding-divisional-court-leave-gate": {"12.06"},
    "issue.class-proceeding-leave-motion-and-post-leave-procedure": {"12.06"},
    "issue.same-interest-representative-defendant": {"12.07"},
    "issue.association-or-trade-union-representative-claim": {"12.08"},
}


def test_rule_12_packets_preserve_class_and_other_representative_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_12_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="class or representative proceeding under Rule 12",
                    max_adjacent_rooms=7,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_12_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(not packet.forms for packet in packets.values())

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "the law foundation of ontario" in statements
    assert "certification-motion notice" in statements
    assert "examined in addition to the party" in statements
    assert "do not apply when a class member is examined" in statements
    assert "received financial support from the defined fund" in statements
    assert "opportunity to present evidence and submissions" in statements
    assert "distribution of the stated awards" in statements
    assert "directions about pleadings and other procedural matters" in statements
    assert "judge other than the judge who made the order" in statements
    assert "there has been a miscarriage of justice" in statements
    assert "notice of motion must use form 37a" in statements
    assert "within seven days after leave" in statements
    assert "defend a proceeding on behalf of or for the benefit of all" in statements
    assert "unduly expensive or inconvenient" in statements


def test_rule_12_journey_reaches_class_lifecycle_and_distinct_representative_routes(
    ontario_registry: Path,
) -> None:
    root = "issue.class-proceeding-defined-terms-and-title"
    discovery = "issue.class-member-discovery-treatment-and-exclusions"
    costs = "issue.funded-class-proceeding-costs-and-foundation-participation"
    directions = "issue.class-judgment-settlement-and-certification-directions"
    gate = "issue.class-proceeding-divisional-court-leave-gate"
    procedure = "issue.class-proceeding-leave-motion-and-post-leave-procedure"
    defendant = "issue.same-interest-representative-defendant"
    association = "issue.association-or-trade-union-representative-claim"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, root, max_depth=2)
        overview = explore_issue(registry, root)
        lifecycle = explore_issue_journey(registry, gate, max_depth=1)
        defendant_room = explore_issue(registry, defendant)

    assert {discovery, costs, directions, gate} <= {
        room.issue_id for room in overview.adjacent_issues
    }
    assert {
        root,
        association,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert "provision.rules-12.07" in {
        provision.provision_id for provision in defendant_room.provisions
    }
    assert {gate, procedure} <= {room.issue.issue_id for room in lifecycle.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (association, PalaceRelation.ALTERNATIVE_TO, root) in edges
    assert (
        gate,
        PalaceRelation.PREREQUISITE_FOR,
        procedure,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in lifecycle.edges
    }


def test_every_live_rule_12_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("12")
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

    assert len(live) == 8
    assert len(group.provisions) == 8
    assert grounded == live
