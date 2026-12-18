from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.ontario-court-transcript-ordering-guidance"
ROOM_ID = "issue.appeal-evidence-and-transcripts"
PROVISION_IDS = {
    "provision.court-transcript-certified-record-and-use",
    "provision.court-transcript-authorized-ordering-route",
    "provision.court-transcript-restrictions-and-fee-source",
}
PROPOSITION_IDS = {
    "proposition.court-transcript-is-certified-and-authorized",
    "proposition.court-transcript-order-is-arranged-with-transcriptionist",
    "proposition.court-transcript-may-have-restrictions-and-regulated-fees",
}


def test_existing_appeal_transcript_room_includes_official_ordering_guidance(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ROOM_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in room.provisions} >= PROVISION_IDS
    assert {
        item.proposition_id
        for item in (room.propositions.governing + room.propositions.limiting)
    } >= PROPOSITION_IDS
    assert AUTHORITY_ID in {item.authority_id for item in room.authorities}
    assert room.issue.completeness_items and room.issue.limits

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions == len(PROVISION_IDS)


def test_appeal_transcript_journey_carries_ordering_guidance_to_perfection(
    ontario_registry: Path,
) -> None:
    records = "issue.appeal-records-and-appellant-factum"
    perfection = "issue.appeal-perfection-and-listing"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ROOM_ID, max_depth=3)

    assert {ROOM_ID, records, perfection} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (ROOM_ID, PalaceRelation.PREREQUISITE_FOR, records),
        (records, PalaceRelation.PREREQUISITE_FOR, perfection),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {item.provision_id for item in journey.provisions} >= PROVISION_IDS
    assert AUTHORITY_ID in {item.authority_id for item in journey.authorities}
