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

RULE_13_ROOMS = {
    "issue.added-party-intervention": {"13.01"},
    "issue.friend-of-the-court-intervention": {"13.02"},
    "issue.appellate-intervention-decision-maker": {"13.03"},
}


def test_rule_13_packets_preserve_party_nonparty_and_appellate_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_13_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="intervention in a civil proceeding",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_13_ROOMS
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
    assert "potential adverse effect from a judgment" in statements
    assert "question of law or fact shared with a party" in statements
    assert "unduly delay or prejudice" in statements
    assert "without becoming a party" in statements
    assert "presiding judge or associate judge" in statements
    assert (
        "chief justice or associate chief justice of the superior court" in statements
    )
    assert "chief justice or associate chief justice of ontario" in statements


def test_rule_13_journey_exposes_each_intervention_status_and_court_level(
    ontario_registry: Path,
) -> None:
    added = "issue.added-party-intervention"
    friend = "issue.friend-of-the-court-intervention"
    appellate = "issue.appellate-intervention-decision-maker"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, added, max_depth=1)

    assert {added, friend, appellate} <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (added, PalaceRelation.ALTERNATIVE_TO, friend) in edges
    assert (added, PalaceRelation.AFFECTS, appellate) in edges


def test_every_live_rule_13_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("13")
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
