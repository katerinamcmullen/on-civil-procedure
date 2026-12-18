from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-divisional-court-consolidated-practice-direction"
ISSUE_ID = "issue.provincial-electronic-document-naming"
PROVISION_IDS = {
    "provision.scj-divisional-pd-29-document-name-fields",
    "provision.scj-divisional-pd-32-document-name-exclusions",
    "provision.scj-divisional-pd-51-case-center-naming",
}


def test_existing_document_naming_room_covers_divisional_court(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in room.provisions} >= PROVISION_IDS
    assert AUTHORITY_ID in {item.authority_id for item in room.authorities}
    assert {
        "proposition.provincial-electronic-document-name-identifies-document-party-and-date",
        "proposition.civil-electronic-document-name-omits-firm-abbreviations-file-and-form-numbers",
    } <= {
        item.proposition_id
        for item in (room.propositions.governing + room.propositions.limiting)
    }

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions > len(PROVISION_IDS)
    assert authority.truncated


def test_document_naming_journey_carries_divisional_grounding_into_case_center(
    ontario_registry: Path,
) -> None:
    case_center = "issue.case-center-format-compendium-and-file-distinction"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=2)

    assert {ISSUE_ID, case_center} <= {room.issue.issue_id for room in journey.rooms}
    assert (
        ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        case_center,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {item.provision_id for item in journey.provisions} >= PROVISION_IDS
    assert AUTHORITY_ID in {item.authority_id for item in journey.authorities}
