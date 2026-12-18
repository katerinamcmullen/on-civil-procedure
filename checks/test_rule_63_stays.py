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

RULE_63_ROOMS = {
    "issue.appeal-automatic-stay": {"63.01"},
    "issue.appeal-discretionary-stay": {"63.02"},
    "issue.stay-effect-and-enforcement": {"63.03"},
}


def test_rule_63_packets_ground_civil_stay_routes_and_boundaries(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_63_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 63 civil appeal stay",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_63_ROOMS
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
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
        )
    ).casefold()
    assert "payment-of-money provision" in statements
    assert "refusing to set aside a default judgment" in statements
    assert "trial-court stay expires" in statements
    assert "settling, issuing, or entering the order" in statements
    assert "bars any instruction or direction to the sheriff" in statements
    assert "security satisfactory to the court" in statements


def test_rule_63_automatic_and_ordered_stays_converge_on_enforcement_effects(
    ontario_registry: Path,
) -> None:
    automatic = "issue.appeal-automatic-stay"
    ordered = "issue.appeal-discretionary-stay"
    effect = "issue.stay-effect-and-enforcement"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, automatic, max_depth=2)

    assert {
        automatic,
        ordered,
        effect,
        "issue.enforcement",
        "issue.order-settlement-and-signing",
        "issue.costs-assessment-initiation",
        "issue.seizure-and-sale-issuance",
    } == {room.issue.issue_id for room in journey.rooms}
    assert {
        (automatic, PalaceRelation.ALTERNATIVE_TO, ordered),
        (automatic, PalaceRelation.PREREQUISITE_FOR, effect),
        (ordered, PalaceRelation.PREREQUISITE_FOR, effect),
        (effect, PalaceRelation.AFFECTS, "issue.enforcement"),
        (effect, PalaceRelation.AFFECTS, "issue.order-settlement-and-signing"),
        (effect, PalaceRelation.AFFECTS, "issue.costs-assessment-initiation"),
        (effect, PalaceRelation.AFFECTS, "issue.seizure-and-sale-issuance"),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_63_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_63_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("63").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live
