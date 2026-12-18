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

RULE_74_1_ROOMS = {
    "issue.small-estate-definition-and-rule-choice": {"74.1.01", "74.1.02"},
    "issue.small-estate-certificate-application-materials": {"74.1.03"},
    "issue.small-estate-beneficiary-notification": {"74.1.03"},
    "issue.small-estate-certificate-issuance": {"74.1.04"},
    "issue.small-estate-certificate-amendment": {"74.1.05"},
    "issue.estate-no-longer-small-after-additional-assets": {"74.1.06"},
}


def test_rule_74_1_packets_ground_small_estate_routes_without_form_records(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_74_1_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 74.1 small estate certificate",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_74_1_ROOMS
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
        for proposition in (packet.propositions.governing + packet.propositions.context)
    ).casefold()
    assert "rather than defining a separate threshold" in statements
    assert "remainder of rule 74 continues" in statements
    assert "unavailable-witness" in statements
    assert "at least 30 days" in statements
    assert "charities and contingent beneficiaries" in statements
    assert "estate is evidenced as small at death" in statements
    assert "automatically revokes the original" in statements
    assert "ordinary rule 74 appointment certificate" in statements


def test_rule_74_1_journeys_connect_initial_and_later_asset_routes(
    ontario_registry: Path,
) -> None:
    choice = "issue.small-estate-definition-and-rule-choice"
    materials = "issue.small-estate-certificate-application-materials"
    notification = "issue.small-estate-beneficiary-notification"
    issuance = "issue.small-estate-certificate-issuance"
    amendment = "issue.small-estate-certificate-amendment"
    no_longer_small = "issue.estate-no-longer-small-after-additional-assets"
    ordinary = "issue.estate-trustee-appointment-application-material"

    with Registry.open(ontario_registry) as registry:
        initial = explore_issue_journey(registry, choice, max_depth=3)
        later_assets = explore_issue_journey(registry, amendment, max_depth=2)

    assert {choice, materials, notification, issuance, ordinary} <= {
        room.issue.issue_id for room in initial.rooms
    }
    assert {
        (choice, PalaceRelation.ALTERNATIVE_TO, ordinary),
        (choice, PalaceRelation.PREREQUISITE_FOR, materials),
        (materials, PalaceRelation.PREREQUISITE_FOR, notification),
        (notification, PalaceRelation.PREREQUISITE_FOR, issuance),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in initial.edges
    }
    assert {amendment, no_longer_small, ordinary} <= {
        room.issue.issue_id for room in later_assets.rooms
    }
    assert {
        (amendment, PalaceRelation.ALTERNATIVE_TO, no_longer_small),
        (no_longer_small, PalaceRelation.PREREQUISITE_FOR, ordinary),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in later_assets.edges
    }


def test_every_live_rule_74_1_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("74.1")
        confirmations = [
            confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        ]

    assert len(confirmations) == 6
    assert all(result.issue_ids for result in confirmations)
    assert all(
        result.propositions.governing
        or result.propositions.context
        or result.propositions.limiting
        for result in confirmations
    )
