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

RULE_14_LATER_ROOMS = {
    "issue.originating-process-party-titles": {"14.06"},
    "issue.registrar-originating-process-issuance": {"14.07"},
    "issue.action-originating-process-service-window": {"14.08"},
    "issue.nonpleading-originating-process-striking-or-amendment": {"14.09"},
    "issue.money-only-claim-payment-and-dismissal": {"14.10"},
}


def test_rule_14_later_packets_preserve_title_issuance_service_and_resolution(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_14_LATER_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="later originating-process step under Rule 14",
                    max_adjacent_rooms=6,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_14_LATER_ROOMS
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
            packet.propositions.governing + packet.propositions.exception
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "naming all parties" in statements
    assert "commencing party as plaintiff" in statements
    assert "rule 74, 74.1, or 75" in statements
    assert "dating and signing it, sealing" in statements
    assert "filed in the court file when it is issued" in statements
    assert "served within six months after it is issued" in statements
    assert "notice and statement of claim must be served together" in statements
    assert "same manner as a pleading" in statements
    assert "pays the claim and claimed costs" in statements
    assert "pay the claim plus $400" in statements
    assert "costs assessed under rule 58" in statements


def test_rule_14_journey_reaches_issuance_service_amendment_and_payment(
    ontario_registry: Path,
) -> None:
    root = "issue.originating-process-commencement-exceptions-and-later-facts"
    title = "issue.originating-process-party-titles"
    issuance = "issue.registrar-originating-process-issuance"
    service = "issue.action-originating-process-service-window"
    amendment = "issue.nonpleading-originating-process-striking-or-amendment"
    claim = "issue.statement-of-claim-and-notice-of-action-route"
    payment = "issue.money-only-claim-payment-and-dismissal"

    with Registry.open(ontario_registry) as registry:
        root_journey = explore_issue_journey(registry, root, max_depth=3)
        claim_journey = explore_issue_journey(registry, claim, max_depth=1)

    assert {root, title, issuance, service, amendment} <= {
        room.issue.issue_id for room in root_journey.rooms
    }
    assert {claim, payment} <= {room.issue.issue_id for room in claim_journey.rooms}
    root_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in root_journey.edges
    }
    assert (root, PalaceRelation.PREREQUISITE_FOR, title) in root_edges
    assert (title, PalaceRelation.PREREQUISITE_FOR, issuance) in root_edges
    assert (issuance, PalaceRelation.PREREQUISITE_FOR, service) in root_edges
    assert (root, PalaceRelation.PREREQUISITE_FOR, amendment) in root_edges


def test_every_live_rule_14_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("14")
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
    revoked = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None and provision.catalog.status.value == "revoked"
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

    assert len(live) == 11
    assert revoked == {"14.04"}
    assert grounded == live
