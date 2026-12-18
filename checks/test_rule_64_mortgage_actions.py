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

RULE_64_ROOMS = {
    "issue.mortgage-action-scope-and-default-reference": {"64.01", "64.02"},
    "issue.mortgage-foreclosure-parties-redemption-and-default": {"64.03"},
    "issue.mortgage-foreclosure-orders-and-sale-conversion": {"64.03"},
    "issue.mortgage-sale-action": {"64.04"},
    "issue.mortgage-redemption-action": {"64.05"},
    "issue.mortgage-reference-parties-and-notice": {"64.06"},
    "issue.mortgage-reference-accounts-report-and-payment": {"64.06"},
}


def test_rule_64_packets_ground_each_mortgage_route(ontario_registry: Path) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_64_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 64 mortgage action",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_64_ROOMS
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
    assert "seven days notice" in statements
    assert "sixty days after the account" in statements
    assert "sale may be directed instead of foreclosure" in statements
    assert "subsequent encumbrancer cannot request or exercise redemption" in statements
    assert "every redemption judgment must direct a reference" in statements
    assert "ten listed functions" in statements
    assert "default further period is thirty days" in statements


def test_rule_64_traverses_mortgage_remedies_into_reference_procedure(
    ontario_registry: Path,
) -> None:
    foreclosure = "issue.mortgage-foreclosure-orders-and-sale-conversion"
    sale = "issue.mortgage-sale-action"
    participants = "issue.mortgage-reference-parties-and-notice"
    accounts = "issue.mortgage-reference-accounts-report-and-payment"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, foreclosure, max_depth=3)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {
        foreclosure,
        sale,
        participants,
        accounts,
        "issue.reference-directions-and-participation",
        "issue.reference-claims-and-accounts",
        "issue.reference-payments",
        "issue.reference-sales",
    } <= room_ids
    assert {
        (foreclosure, PalaceRelation.ALTERNATIVE_TO, sale),
        (foreclosure, PalaceRelation.PREREQUISITE_FOR, participants),
        (participants, PalaceRelation.PREREQUISITE_FOR, accounts),
        (
            participants,
            PalaceRelation.AFFECTS,
            "issue.reference-directions-and-participation",
        ),
        (
            accounts,
            PalaceRelation.AFFECTS,
            "issue.reference-claims-and-accounts",
        ),
        (accounts, PalaceRelation.AFFECTS, "issue.reference-payments"),
        (accounts, PalaceRelation.AFFECTS, "issue.reference-sales"),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_every_live_rule_64_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_64_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("64").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live
