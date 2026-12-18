from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import AuthorityKind, PalaceRelation

AUTHORITY_ID = "authority.scj-central-east-consolidated-practice-direction"
ISSUE_ID = "issue.central-east-short-motion-and-application"
PROVISION_IDS = {
    "provision.scj-central-east-pd-scope",
    "provision.scj-central-east-pd-43-to-47",
    "provision.scj-central-east-pd-48-to-52",
    "provision.scj-central-east-pd-53-to-54",
    "provision.scj-central-east-pd-55-to-59",
}
PROPOSITION_IDS = {
    "proposition.central-east-direction-applies-with-provincial-directions",
    "proposition.central-east-short-motion-route-is-one-hour-or-less",
    "proposition.central-east-short-motion-materials-move-from-filing-to-case-center",
    "proposition.central-east-short-motion-confirmation-has-three-timing-routes",
    "proposition.central-east-unconfirmed-short-matter-is-vacated",
    "proposition.central-east-confirmation-identifies-issues-materials-and-total-time",
    "proposition.central-east-late-materials-remain-for-the-presiding-judge",
}


def test_central_east_short_motion_room_returns_current_regional_direction(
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
    assert {
        item.proposition_id
        for item in (
            room.propositions.governing
            + room.propositions.limiting
            + room.propositions.exception
        )
    } >= PROPOSITION_IDS
    assert AUTHORITY_ID in {item.authority_id for item in room.authorities}
    assert room.issue.completeness_items and room.issue.limits

    assert authority.authority.authority_kind is AuthorityKind.PRACTICE_DIRECTION
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions >= len(PROVISION_IDS)


def test_central_east_short_motion_journey_carries_common_legal_context(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.noticed-motion-confirmation-and-consequences",
        "issue.application-confirmation-and-no-hearing-consequence",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.provincial-hearing-time-estimate-consequences",
        "issue.computation-and-extension-of-time",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert set(rooms[ISSUE_ID].provision_ids) >= PROVISION_IDS
    assert (
        "provision.rules-37.10.1"
        in rooms["issue.noticed-motion-confirmation-and-consequences"].provision_ids
    )
    assert (
        "provision.rules-38.09.1"
        in rooms[
            "issue.application-confirmation-and-no-hearing-consequence"
        ].provision_ids
    )
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    } <= {item.authority_id for item in journey.authorities}
