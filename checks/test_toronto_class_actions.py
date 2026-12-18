from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY_ID = (
    "authority.scj-consolidated-civil-provincial-practice-direction"
)
ASSIGNMENT_ID = "issue.toronto-class-action-assignment"
CONFERENCE_ID = "issue.toronto-class-action-case-management-conference"
MOTION_ID = "issue.toronto-class-action-motion-mode-and-materials"
OUT_OF_TOWN_ID = "issue.toronto-class-action-out-of-town-case-management"
PROVISION_IDS = {
    "provision.scj-toronto-pd-class-1-assignment",
    "provision.scj-toronto-pd-class-2-to-4-motion-mode-and-materials",
    "provision.scj-toronto-pd-class-5-to-6-case-management-conference",
    "provision.scj-toronto-pd-class-7-to-9-out-of-town-case-management",
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


def _edges(journey):
    return {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def _proposition_ids(exploration) -> set[str]:
    groups = exploration.propositions
    return {
        proposition.proposition_id
        for propositions in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in propositions
    }


def test_toronto_class_action_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_assignment_traverses_conference_motion_and_shared_procedure(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ASSIGNMENT_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        ASSIGNMENT_ID,
        CONFERENCE_ID,
        MOTION_ID,
        "issue.class-proceeding-defined-terms-and-title",
        "issue.method-of-attendance-and-objections",
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.ontario-courts-public-portal",
        "issue.toronto-motion-and-application-hearing-materials",
        "issue.toronto-specialist-and-managed-associate-judge-motions",
    } <= set(rooms)
    assert {
        (ASSIGNMENT_ID, PalaceRelation.PREREQUISITE_FOR, CONFERENCE_ID),
        (CONFERENCE_ID, PalaceRelation.PREREQUISITE_FOR, MOTION_ID),
    } <= _edges(journey)
    assert (
        "provision.rules-12.01"
        in rooms["issue.class-proceeding-defined-terms-and-title"].provision_ids
    )
    assert (
        "provision.rules-1.08"
        in rooms["issue.method-of-attendance-and-objections"].provision_ids
    )
    assert (
        "provision.rules-37.10"
        in rooms[
            "issue.motion-record-contents-and-supplemental-materials"
        ].provision_ids
    )
    assert (
        "provision.rules-4.05.2.1"
        in rooms["issue.ontario-courts-public-portal"].provision_ids
    )
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_class_motion_reuses_general_toronto_and_specialist_motion_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, MOTION_ID)
        journey = explore_issue_journey(registry, MOTION_ID, max_depth=1)

    assert {
        "proposition.toronto-class-motion-mode-needs-conference-approval-and-distinct-delivery",
        "proposition.toronto-specialist-list-associate-judge-motion-needs-list-judge-direction",
    } <= _proposition_ids(exploration)
    assert {
        MOTION_ID,
        "issue.method-of-attendance-and-objections",
        "issue.motion-record-contents-and-supplemental-materials",
        "issue.ontario-courts-public-portal",
        "issue.toronto-motion-and-application-hearing-materials",
        "issue.toronto-specialist-and-managed-associate-judge-motions",
    } <= set(_rooms(journey))
    statement = " ".join(
        proposition.statement
        for propositions in (
            exploration.propositions.governing,
            exploration.propositions.supporting,
            exploration.propositions.limiting,
            exploration.propositions.contrary,
            exploration.propositions.exception,
            exploration.propositions.context,
        )
        for proposition in propositions
    ).casefold()
    assert all(
        mode in statement
        for mode in (
            "in writing",
            "audio conference",
            "video conference",
            "in person",
        )
    )


def test_out_of_town_route_keeps_submission_and_toronto_hearing_channels_distinct(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, OUT_OF_TOWN_ID)
        journey = explore_issue_journey(registry, OUT_OF_TOWN_ID, max_depth=3)

    rooms = _rooms(journey)
    assert {
        OUT_OF_TOWN_ID,
        CONFERENCE_ID,
        MOTION_ID,
        "issue.civil-submissions-online-portal",
        "issue.ontario-courts-public-portal",
        "issue.toronto-motion-and-application-hearing-materials",
    } <= set(rooms)
    assert {
        (OUT_OF_TOWN_ID, PalaceRelation.PREREQUISITE_FOR, CONFERENCE_ID),
        (OUT_OF_TOWN_ID, PalaceRelation.AFFECTS, MOTION_ID),
        (
            OUT_OF_TOWN_ID,
            PalaceRelation.AFFECTS,
            "issue.civil-submissions-online-portal",
        ),
    } <= _edges(journey)
    assert (
        "provision.rules-4.05.2"
        in rooms["issue.civil-submissions-online-portal"].provision_ids
    )
    assert (
        "provision.rules-4.05.2.1"
        in rooms["issue.ontario-courts-public-portal"].provision_ids
    )
    assert {
        "proposition.toronto-out-of-town-class-management-needs-team-lead-approval",
        "proposition.toronto-out-of-town-class-hearing-creates-and-reuses-file-number",
    } <= _proposition_ids(exploration)
