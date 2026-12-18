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

RULE_16_FOUNDATION_ROOMS = {
    "issue.originating-process-personal-alternative-and-deemed-service": {"16.01"},
    "issue.ordinary-document-recipient-and-delivery-methods": {"16.01"},
    "issue.personal-service-general-public-and-business-recipients": {"16.02"},
    "issue.personal-service-crown-attorney-general-and-absentee": {"16.02"},
    "issue.personal-service-minor-and-mentally-incapable-person": {"16.02"},
    "issue.alternative-service-lawyer-acceptance-and-mail-acknowledgement": {"16.03"},
    "issue.alternative-service-residence-and-unlocatable-corporation": {"16.03"},
    "issue.alternative-email-service-on-ontario-public-offices": {"16.03"},
}


def test_rule_16_foundation_packets_preserve_service_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_16_FOUNDATION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="service method and recipient under Rules 16.01 to 16.03",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_16_FOUNDATION_ROOMS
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
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "served personally under rule 16.02" in statements
    assert "notice of intent to defend" in statements
    assert "unless a rule or court order" in statements
    assert "serving the lawyer of record" in statements
    assert "subscribed electronic document exchange" in statements
    assert "between 4 p.m. and midnight" in statements
    assert "leaving a copy of the document with the individual" in statements
    assert "chair, mayor, warden, reeve" in statements
    assert "officer, director, agent" in statements
    assert "one or more partners" in statements
    assert "need not produce or possess the original" in statements
    assert "external statutory route" in statements
    assert "crown law office (civil law)" in statements
    assert "absentee's litigation guardian" in statements
    assert "children's lawyer a copy" in statements
    assert "authorized guardian or personal-care attorney" in statements
    assert "endorses an acceptance and its date" in statements
    assert "date the sender receives the card" in statements
    assert "apparent adult member of the same household" in statements
    assert "effective on the fifth day after mailing" in statements
    assert "last ministry-recorded address" in statements
    assert "service address specified on the ministry website" in statements


def test_rule_16_foundation_journey_traverses_service_method_and_recipient_forks(
    ontario_registry: Path,
) -> None:
    root = "issue.originating-process-personal-alternative-and-deemed-service"
    ordinary = "issue.ordinary-document-recipient-and-delivery-methods"
    general = "issue.personal-service-general-public-and-business-recipients"
    public = "issue.personal-service-crown-attorney-general-and-absentee"
    disability = "issue.personal-service-minor-and-mentally-incapable-person"
    accepted = "issue.alternative-service-lawyer-acceptance-and-mail-acknowledgement"
    residence = "issue.alternative-service-residence-and-unlocatable-corporation"
    public_email = "issue.alternative-email-service-on-ontario-public-offices"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, root, max_depth=3)
        accepted_overview = explore_issue(registry, accepted)

    assert {
        root,
        ordinary,
        general,
        public,
        disability,
        accepted,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {residence, public_email} <= {
        room.issue_id for room in accepted_overview.adjacent_issues
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (root, PalaceRelation.ALTERNATIVE_TO, ordinary) in edges
    assert (root, PalaceRelation.PREREQUISITE_FOR, general) in edges
    assert (root, PalaceRelation.PREREQUISITE_FOR, accepted) in edges
    assert (general, PalaceRelation.ALTERNATIVE_TO, public) in edges
    assert (public, PalaceRelation.ALTERNATIVE_TO, disability) in edges


def test_rule_16_foundation_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"16.01", "16.02", "16.03"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
