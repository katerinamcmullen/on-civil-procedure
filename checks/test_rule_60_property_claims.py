from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation
from ontario_civil_procedure.registry import RelationDirection

PROPERTY_CLAIM_ROOMS = (
    "issue.sheriff-seized-property-ownership-claim",
    "issue.sheriff-property-claim-interpleader-route",
)


def test_property_claim_traverses_from_notice_to_both_interpleader_outcomes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = registry.issue_neighborhood(
            PROPERTY_CLAIM_ROOMS[0],
            relations=(PalaceRelation.PREREQUISITE_FOR,),
            direction=RelationDirection.OUTGOING,
            max_depth=2,
            max_issues=5,
            max_linked_records=50,
            max_edges=100,
        )

    assert {issue.issue_id for issue in journey.issues} == set(PROPERTY_CLAIM_ROOMS)
    assert {(edge.source_issue_id, edge.target_id) for edge in journey.issue_edges} == {
        (PROPERTY_CLAIM_ROOMS[0], PROPERTY_CLAIM_ROOMS[1])
    }
    linked_ids = {attachment.edge.target_id for attachment in journey.attachments}
    assert {
        "provision.rules-60.13",
        "proposition.sheriff-notifies-filed-creditors-and-they-answer-within-seven-days",
        "proposition.required-creditor-admissions-cause-sheriff-to-release-property",
        "proposition.no-specified-creditor-dispute-triggers-interpleader-warning-before-release",
        "proposition.creditor-dispute-triggers-claimant-interpleader-warning-before-abandonment",
    } <= linked_ids


def test_rule_60_13_analysis_preserves_response_and_interpleader_forks(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packets = [
            analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 60.13 sheriff property claim",
                    max_adjacent_rooms=10,
                ),
            )
            for issue_id in PROPERTY_CLAIM_ROOMS
        ]

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } == {"provision.rules-60.13"}
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)

    claim_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    assert "taken or intended to be taken" in claim_text
    assert "within seven days after receiving notice" in claim_text
    assert "directing creditor's admission" in claim_text

    interpleader_text = " ".join(
        proposition.statement for proposition in packets[1].propositions.governing
    )
    assert "every creditor with a filed enforcement process" in interpleader_text
    assert "property will be released" in interpleader_text
    assert "claim were abandoned" in interpleader_text
    assert interpleader_text.count("within sixty days") == 2
