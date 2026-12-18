from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue, explore_issue_journey
from ontario_civil_procedure.model import PalaceRelation

SHORT_ID = "issue.east-region-short-motion-and-application-routing"
CONFIRM_ID = "issue.east-region-motion-and-application-confirmation"
LONG_ID = "issue.east-region-long-matter-triage-and-special-appointment"
PRETRIAL_ID = "issue.east-region-pretrial-scheduling-and-materials"
ADJOURN_ID = "issue.east-region-trial-and-pretrial-adjournment"
CASE_MANAGEMENT_ID = "issue.east-region-civil-case-management-route"
OTTAWA_CASE_MANAGEMENT_ID = "issue.east-region-ottawa-associate-judge-case-management"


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


def test_east_motion_routes_preserve_classification_confirmation_and_triage(
    ontario_registry: Path,
) -> None:
    expected = {
        SHORT_ID: {
            "proposition.east-short-matter-threshold-routes-to-county-motions-day",
            "proposition.east-booked-motion-needs-immediate-notice-filing-and-fee",
            "proposition.east-civil-timelines-strictly-follow-the-rules",
        },
        CONFIRM_ID: {
            (
                "proposition.east-every-motion-and-application-needs-five-day-"
                "confirmation"
            ),
            (
                "proposition.east-confirmation-identifies-all-materials-"
                "endorsements-and-orders"
            ),
            ("proposition.east-unconfirmed-motion-or-application-will-not-be-heard"),
        },
        LONG_ID: {
            (
                "proposition.east-long-matter-uses-local-triage-and-ottawa-"
                "associate-judge-route"
            ),
            (
                "proposition.east-special-appointment-needs-confirmation-and-"
                "judicial-approval-to-change"
            ),
        },
    }

    with Registry.open(ontario_registry) as registry:
        rooms = {issue_id: explore_issue(registry, issue_id) for issue_id in expected}
        short_journey = explore_issue_journey(registry, SHORT_ID, max_depth=1)
        long_journey = explore_issue_journey(registry, LONG_ID, max_depth=1)
        confirmation_journey = explore_issue_journey(registry, CONFIRM_ID, max_depth=1)

    for issue_id, proposition_ids in expected.items():
        assert proposition_ids <= _proposition_ids(rooms[issue_id])

    short_rooms = {room.issue.issue_id: room for room in short_journey.rooms}
    long_rooms = {room.issue.issue_id: room for room in long_journey.rooms}
    confirmation_rooms = {
        room.issue.issue_id: room for room in confirmation_journey.rooms
    }
    assert {
        SHORT_ID,
        CONFIRM_ID,
        "issue.motion-county-and-hearing-date",
        "issue.application-place-date-and-counterapplication",
        "issue.motion-notice-filing-and-abandonment",
        "issue.computation-and-extension-of-time",
    } <= set(short_rooms)
    assert {
        LONG_ID,
        CONFIRM_ID,
        "issue.motion-county-and-hearing-date",
        "issue.application-place-date-and-counterapplication",
        "issue.case-management-conferences",
    } <= set(long_rooms)
    assert (
        "provision.rules-37.10.1"
        in confirmation_rooms[
            "issue.noticed-motion-confirmation-and-consequences"
        ].provision_ids
    )
    assert (
        "provision.rules-38.09.1"
        in confirmation_rooms[
            "issue.application-confirmation-and-no-hearing-consequence"
        ].provision_ids
    )


def test_east_pretrial_and_trial_routes_reach_rule_lifecycle_rooms(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        pretrial = explore_issue_journey(registry, PRETRIAL_ID, max_depth=1)
        adjournment = explore_issue_journey(registry, ADJOURN_ID, max_depth=1)

    pretrial_rooms = {room.issue.issue_id: room for room in pretrial.rooms}
    adjournment_rooms = {room.issue.issue_id: room for room in adjournment.rooms}
    assert {
        PRETRIAL_ID,
        "issue.action-pretrial-conference-scheduling",
        "issue.pretrial-documents-and-costs",
        "issue.pretrial-attendance-authority-and-agenda",
        "issue.case-center-scope-uploads-and-deadlines",
    } <= set(pretrial_rooms)
    assert {
        ADJOURN_ID,
        "issue.trial-attendance-and-adjournment",
        "issue.action-pretrial-conference-scheduling",
    } <= set(adjournment_rooms)
    assert (
        "provision.rules-50.02"
        in pretrial_rooms["issue.action-pretrial-conference-scheduling"].provision_ids
    )
    assert (
        "provision.rules-52.02"
        in adjournment_rooms["issue.trial-attendance-and-adjournment"].provision_ids
    )


def test_east_case_management_journey_branches_between_rules_37_50_and_77(
    ontario_registry: Path,
) -> None:
    formal = "issue.complicated-proceeding-motion-assignment"
    conference = "issue.rule-50-case-conference-route-agenda-and-powers"
    rule_77 = "issue.civil-case-management-application-and-exclusions"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CASE_MANAGEMENT_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        CASE_MANAGEMENT_ID,
        OTTAWA_CASE_MANAGEMENT_ID,
        formal,
        conference,
        rule_77,
    } <= set(rooms)
    assert {
        (
            CASE_MANAGEMENT_ID,
            PalaceRelation.PREREQUISITE_FOR,
            OTTAWA_CASE_MANAGEMENT_ID,
        ),
        (CASE_MANAGEMENT_ID, PalaceRelation.AFFECTS, formal),
        (CASE_MANAGEMENT_ID, PalaceRelation.AFFECTS, conference),
        (OTTAWA_CASE_MANAGEMENT_ID, PalaceRelation.AFFECTS, conference),
        (OTTAWA_CASE_MANAGEMENT_ID, PalaceRelation.AFFECTS, rule_77),
    } <= edges
    assert "provision.rules-37.15" in rooms[formal].provision_ids
    assert "provision.rules-50.13" in rooms[conference].provision_ids
    assert "provision.rules-77.02" in rooms[rule_77].provision_ids
