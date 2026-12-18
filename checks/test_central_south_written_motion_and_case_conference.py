from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-central-south-consolidated-practice-direction"
WRITTEN_ID = "issue.central-south-written-and-unopposed-motion-filing"
CONFERENCE_ID = "issue.central-south-civil-case-conference-request"
PROVISION_IDS = {
    "provision.scj-central-south-pd-144",
    "provision.scj-central-south-pd-145-to-147",
}


def _proposition_ids(room) -> set[str]:
    groups = room.propositions
    return {
        proposition.proposition_id
        for proposition in (
            groups.governing
            + groups.supporting
            + groups.limiting
            + groups.contrary
            + groups.exception
            + groups.context
        )
    }


def test_written_motion_and_case_conference_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        written = explore_issue(registry, WRITTEN_ID)
        conference = explore_issue(registry, CONFERENCE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert "provision.scj-central-south-pd-144" in {
        item.provision_id for item in written.provisions
    }
    assert "provision.scj-central-south-pd-145-to-147" in {
        item.provision_id for item in conference.provisions
    }
    assert {
        "proposition.central-south-written-and-unopposed-motions-use-court-office",
        (
            "proposition.central-south-written-and-unopposed-motions-prohibit-"
            "direct-delivery"
        ),
    } <= _proposition_ids(written)
    assert {
        (
            "proposition.central-south-case-conference-request-precedes-case-"
            "center-materials"
        ),
        (
            "proposition.central-south-case-conference-timetable-route-depends-"
            "on-agreement"
        ),
    } <= _proposition_ids(conference)

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_written_motion_route_retrieves_rules_filing_and_navigation(
    ontario_registry: Path,
) -> None:
    written_rule = "issue.written-motion-routes-and-response"
    order = "issue.draft-order-preparation-and-content"
    navigation = "issue.central-south-motion-document-navigation"
    filing = "issue.provincial-civil-practice-direction-filing-boundary"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, WRITTEN_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {WRITTEN_ID, written_rule, order, navigation, filing} <= set(rooms)
    assert {
        (WRITTEN_ID, PalaceRelation.AFFECTS, written_rule),
        (WRITTEN_ID, PalaceRelation.AFFECTS, order),
        (WRITTEN_ID, PalaceRelation.AFFECTS, navigation),
        (WRITTEN_ID, PalaceRelation.AFFECTS, filing),
    } <= edges
    assert "provision.rules-37.12.1" in rooms[written_rule].provision_ids
    assert "provision.rules-59.03" in rooms[order].provision_ids
    assert "provision.scj-central-south-pd-128" in rooms[navigation].provision_ids
    assert "provision.scj-civil-pd-2" in rooms[filing].provision_ids


def test_case_conference_route_retrieves_rule_50_mode_and_case_center(
    ontario_registry: Path,
) -> None:
    rule = "issue.rule-50-case-conference-route-agenda-and-powers"
    mode = "issue.provincial-conference-and-scheduling-hearing-modes"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    navigation = "issue.central-south-motion-document-navigation"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CONFERENCE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {CONFERENCE_ID, rule, mode, case_center, navigation} <= set(rooms)
    assert {
        (CONFERENCE_ID, PalaceRelation.AFFECTS, rule),
        (CONFERENCE_ID, PalaceRelation.AFFECTS, mode),
        (CONFERENCE_ID, PalaceRelation.AFFECTS, case_center),
        (CONFERENCE_ID, PalaceRelation.AFFECTS, navigation),
    } <= edges
    assert "provision.rules-50.13" in rooms[rule].provision_ids
    assert "provision.scj-civil-pd-56-1-to-4" in rooms[mode].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
