from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-east-region-practice-direction"
MODE_ID = "issue.east-region-civil-hearing-mode-overlay"
CHANGE_ID = "issue.east-region-hearing-mode-change-request"
FILING_ID = "issue.east-region-electronic-filing-and-compendium"
CASE_CENTER_ID = "issue.east-region-case-center-uploads"
PROVISION_IDS = {
    "provision.scj-east-pd-civil-mode-table",
    "provision.scj-east-pd-1-and-4-to-5-mode-context",
    "provision.scj-east-pd-6-to-9-mode-change",
    "provision.scj-east-pd-11-to-12-electronic-filing",
    "provision.scj-east-pd-13-compendium",
    "provision.scj-east-pd-14-to-15-case-center-compliance",
    "provision.scj-east-pd-16-to-17-case-center-access-and-filing",
    "provision.scj-east-pd-18-case-center-links-and-word-files",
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


def test_east_preliminary_civil_routes_are_grounded(
    ontario_registry: Path,
) -> None:
    expected = {
        MODE_ID: {
            "proposition.east-civil-modes-route-by-event-type",
            "proposition.east-virtual-and-in-person-modes-have-regional-meaning",
            "proposition.provincial-hearing-mode-defaults-remain-subject-to-court-discretion",
        },
        CHANGE_ID: {
            (
                "proposition.east-mode-change-needs-discussion-and-interests-"
                "of-justice-explanation"
            ),
            (
                "proposition.east-physical-courtroom-required-for-control-"
                "access-or-contempt"
            ),
            "proposition.east-mode-choice-remains-judicially-discretionary",
            (
                "proposition.east-mode-deviation-needs-advance-request-and-"
                "judicial-approval"
            ),
        },
        FILING_ID: {
            "proposition.east-civil-filing-is-electronic-unless-infeasible",
            "proposition.east-noncompliant-document-is-not-filed-or-uploaded",
            "proposition.east-over-thirty-pages-needs-focused-compendium",
        },
        CASE_CENTER_ID: {
            "proposition.east-case-center-follows-provincial-and-guide-requirements",
            (
                "proposition.east-case-center-noncompliance-may-stop-hearing-"
                "or-bring-terms"
            ),
            (
                "proposition.east-case-center-invite-follows-representation-"
                "or-contact-change"
            ),
            (
                "proposition.east-case-center-upload-requires-accepted-filing-"
                "or-disclosure"
            ),
            ("proposition.east-factum-caselaw-links-use-external-unpassworded-source"),
            (
                "proposition.east-case-center-endorsements-and-draft-orders-"
                "use-word-only"
            ),
        },
    }

    with Registry.open(ontario_registry) as registry:
        rooms = {issue_id: explore_issue(registry, issue_id) for issue_id in expected}
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    for issue_id, proposition_ids in expected.items():
        assert proposition_ids <= _proposition_ids(rooms[issue_id])
        expected_authorities = {AUTHORITY_ID}
        if issue_id == MODE_ID:
            expected_authorities.add(
                "authority.scj-consolidated-civil-provincial-practice-direction"
            )
        assert {
            item.authority_id for item in rooms[issue_id].authorities
        } == expected_authorities
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_east_mode_journey_reaches_change_route_and_shared_standards(
    ontario_registry: Path,
) -> None:
    framework = "issue.provincial-civil-hearing-mode-framework"
    conferences = "issue.provincial-conference-and-scheduling-hearing-modes"
    motions = "issue.provincial-motion-and-application-hearing-modes"
    trials = "issue.provincial-trial-and-assessment-hearing-modes"
    attendance = "issue.method-of-attendance-and-objections"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, MODE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        MODE_ID,
        CHANGE_ID,
        framework,
        conferences,
        motions,
        trials,
        attendance,
    } <= set(rooms)
    assert {
        (MODE_ID, PalaceRelation.PREREQUISITE_FOR, CHANGE_ID),
        (MODE_ID, PalaceRelation.AFFECTS, framework),
        (MODE_ID, PalaceRelation.AFFECTS, conferences),
        (MODE_ID, PalaceRelation.AFFECTS, motions),
        (MODE_ID, PalaceRelation.AFFECTS, trials),
        (CHANGE_ID, PalaceRelation.AFFECTS, attendance),
    } <= edges
    assert "provision.rules-1.08" in rooms[attendance].provision_ids
    assert "provision.scj-civil-pd-56-framework" in rooms[framework].provision_ids


def test_east_filing_and_case_center_journeys_reuse_rule_and_provincial_rooms(
    ontario_registry: Path,
) -> None:
    boundary = "issue.provincial-civil-practice-direction-filing-boundary"
    email = "issue.provincial-email-and-in-person-filing"
    case_scope = "issue.case-center-scope-uploads-and-deadlines"
    case_format = "issue.case-center-format-compendium-and-file-distinction"
    upload_controls = "issue.provincial-case-center-upload-controls"
    factum = "issue.factum-argument-citations-and-electronic-format"

    with Registry.open(ontario_registry) as registry:
        filing = explore_issue_journey(registry, FILING_ID, max_depth=1)
        case_center = explore_issue_journey(registry, CASE_CENTER_ID, max_depth=1)

    filing_rooms = {room.issue.issue_id: room for room in filing.rooms}
    case_rooms = {room.issue.issue_id: room for room in case_center.rooms}
    assert {FILING_ID, boundary, email, case_format} <= set(filing_rooms)
    assert {
        CASE_CENTER_ID,
        case_scope,
        case_format,
        upload_controls,
        factum,
    } <= set(case_rooms)
    assert "provision.rules-4.05.3" in filing_rooms[case_format].provision_ids
    assert "provision.rules-4.05" in filing_rooms[email].provision_ids
    assert "provision.rules-4.05.3" in case_rooms[case_scope].provision_ids
    assert "provision.rules-4.06.1" in case_rooms[factum].provision_ids
