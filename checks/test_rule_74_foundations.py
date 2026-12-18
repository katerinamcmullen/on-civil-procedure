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

RULE_74_FOUNDATION_ROOMS = {
    "issue.estate-non-contentious-definitions": {"74.01"},
    "issue.deposited-will-safekeeping-and-access": {"74.02"},
    "issue.deposited-will-postdeath-delivery-and-records": {"74.02"},
    "issue.estate-proceeding-request-for-notice": {"74.03"},
}


def test_rule_74_foundation_packets_ground_definitions_deposit_and_notice(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_74_FOUNDATION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 74 non-contentious estates",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_74_FOUNDATION_ROOMS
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
    assert "objection to issuing a certificate" in statements
    assert "only from the testator" in statements
    assert "after death, any person may copy or inspect" in statements
    assert "all available trustees must sign" in statements
    assert "expires three years after filing" in statements


def test_rule_74_deposited_will_journey_reaches_postdeath_delivery(
    ontario_registry: Path,
) -> None:
    deposit = "issue.deposited-will-safekeeping-and-access"
    delivery = "issue.deposited-will-postdeath-delivery-and-records"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, deposit, max_depth=1)

    assert {deposit, delivery} <= {room.issue.issue_id for room in journey.rooms}
    assert (deposit, PalaceRelation.PREREQUISITE_FOR, delivery) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_rule_74_foundation_slice_has_grounding_and_category_navigation(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        explorations = {
            issue_id: explore_issue(registry, issue_id)
            for issue_id in RULE_74_FOUNDATION_ROOMS
        }
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for exploration in explorations.values()
            for provision in exploration.provisions
        }

    assert grounded == {"74.01", "74.02", "74.03"}
    assert {
        "issue.deposited-will-safekeeping-and-access",
        "issue.estate-proceeding-request-for-notice",
    } <= {
        issue.issue_id
        for issue in explorations[
            "issue.estate-non-contentious-definitions"
        ].adjacent_issues
    }
