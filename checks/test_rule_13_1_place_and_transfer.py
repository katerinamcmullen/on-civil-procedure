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

RULE_13_1_ROOMS = {
    "issue.place-of-commencement-and-mortgage-county": {"13.1.01"},
    "issue.party-motion-to-transfer-county": {"13.1.02"},
    "issue.interest-of-justice-county-transfer-factors": {"13.1.02"},
    "issue.transfer-motion-location-and-in-person-hearing": {"13.1.02"},
    "issue.court-initiated-county-transfer-and-case-conference": {"13.1.02"},
    "issue.transferred-court-file-and-future-filings": {"13.1.02"},
}


def test_rule_13_1_packets_preserve_commencement_and_transfer_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_13_1_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="county for commencement or transfer under Rule 13.1",
                    max_adjacent_rooms=6,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_13_1_ROOMS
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
    assert "statute or rule requires a proceeding" in statements
    assert "county having a rational connection" in statements
    assert "originating process containing a mortgage-related claim" in statements
    assert "court may on its own initiative or any party's motion" in statements
    assert "a fair hearing is unlikely" in statements
    assert "where substantial events or omissions occurred" in statements
    assert "availability of judges and court facilities" in statements
    assert "proposed destination county" in statements
    assert "after convening a rule 50.13 case conference" in statements
    assert "all further documents required in the proceeding" in statements


def test_rule_13_1_journey_reaches_factors_transfer_routes_and_effect(
    ontario_registry: Path,
) -> None:
    commencement = "issue.place-of-commencement-and-mortgage-county"
    party = "issue.party-motion-to-transfer-county"
    factors = "issue.interest-of-justice-county-transfer-factors"
    location = "issue.transfer-motion-location-and-in-person-hearing"
    court = "issue.court-initiated-county-transfer-and-case-conference"
    effect = "issue.transferred-court-file-and-future-filings"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, commencement, max_depth=2)

    assert {commencement, party, factors, location, court, effect} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (commencement, PalaceRelation.PREREQUISITE_FOR, party) in edges
    assert (party, PalaceRelation.PREREQUISITE_FOR, factors) in edges
    assert (party, PalaceRelation.PREREQUISITE_FOR, location) in edges
    assert (court, PalaceRelation.ALTERNATIVE_TO, party) in edges
    assert (party, PalaceRelation.PREREQUISITE_FOR, effect) in edges


def test_every_live_rule_13_1_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("13.1")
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

    assert len(live) == 2
    assert len(group.provisions) == 2
    assert grounded == live
