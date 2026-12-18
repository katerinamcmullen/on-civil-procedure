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
ELIGIBILITY_ID = "issue.toronto-commercial-list-civil-eligibility"
MODE_ID = "issue.toronto-commercial-list-mode-gowning-and-principles"
COMMENCEMENT_ID = "issue.toronto-commercial-list-commencement-place-and-transfer"
SCHEDULING_ID = "issue.toronto-commercial-list-scheduling-record-and-timetable"
DATES_ID = "issue.toronto-commercial-list-dates-urgency-and-time-estimates"
CHAMBERS_ID = (
    "issue.toronto-commercial-list-chambers-case-conference-and-judicial-mediation"
)
FOUNDATION_PROVISIONS = {
    "provision.scj-toronto-pd-commercial-scope-and-civil-eligibility",
    "provision.scj-toronto-pd-commercial-3-to-8-office-mode-gowning-and-principles",
    "provision.scj-toronto-pd-commercial-9-to-12-commencement-selection-and-place",
    "provision.scj-toronto-pd-commercial-15-to-17-nonmandatory-transfer-and-issuance",
    "provision.scj-toronto-pd-commercial-18-to-22-scheduling-record-and-timetable",
    "provision.scj-toronto-pd-commercial-23-to-29-dates-and-civil-urgency",
    "provision.scj-toronto-pd-commercial-30-hearing-time-estimates",
    "provision.scj-toronto-pd-commercial-31-to-37-chambers-conferences-and-mediation",
}


def _rooms(journey):
    return {room.issue.issue_id: room for room in journey.rooms}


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


def _proposition_text(exploration) -> str:
    groups = exploration.propositions
    return " ".join(
        proposition.statement
        for propositions in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in propositions
    ).casefold()


def test_commercial_list_foundation_direction_is_exactly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=FOUNDATION_PROVISIONS,
        )

    assert {item.provision_id for item in authority.provisions} == FOUNDATION_PROVISIONS


def test_commercial_list_eligibility_returns_civil_scope_and_list_choice(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exploration = explore_issue(registry, ELIGIBILITY_ID)

    assert {
        "proposition.toronto-commercial-direction-applies-with-rules-and-provincial-direction",
        "proposition.toronto-commercial-civil-eligibility-has-nine-subject-matter-routes",
        "proposition.toronto-commercial-nonmandatory-and-residual-routes-preserve-list-choice-and-discretion",
    } <= _proposition_ids(exploration)
    assert "provision.scj-toronto-pd-commercial-scope-and-civil-eligibility" in {
        item.provision_id for item in exploration.provisions
    }


def test_commercial_list_journey_traverses_selection_to_chambers(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ELIGIBILITY_ID, max_depth=4)

    rooms = _rooms(journey)
    assert {
        ELIGIBILITY_ID,
        MODE_ID,
        COMMENCEMENT_ID,
        SCHEDULING_ID,
        DATES_ID,
        CHAMBERS_ID,
    } <= set(rooms)
    assert {
        (ELIGIBILITY_ID, PalaceRelation.PREREQUISITE_FOR, COMMENCEMENT_ID),
        (COMMENCEMENT_ID, PalaceRelation.PREREQUISITE_FOR, SCHEDULING_ID),
        (SCHEDULING_ID, PalaceRelation.PREREQUISITE_FOR, DATES_ID),
        (DATES_ID, PalaceRelation.PREREQUISITE_FOR, CHAMBERS_ID),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (
        "provision.rules-14.05"
        in rooms[
            "issue.application-originating-process-and-statutory-route"
        ].provision_ids
    )
    assert (
        "provision.rules-3.04"
        in rooms["issue.timetable-amendment-and-noncompliance"].provision_ids
    )
    assert "provision.rules-50.13" in rooms[CHAMBERS_ID].provision_ids
    assert {
        AUTHORITY_ID,
        RULES_AUTHORITY_ID,
        PROVINCIAL_AUTHORITY_ID,
    } <= {item.authority_id for item in journey.authorities}


def test_commercial_list_mode_reuses_rules_and_provincial_hearing_framework(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, MODE_ID, max_depth=1)

    rooms = _rooms(journey)
    attendance = "issue.method-of-attendance-and-objections"
    framework = "issue.provincial-civil-hearing-mode-framework"
    motions = "issue.provincial-motion-and-application-hearing-modes"
    assert {MODE_ID, attendance, framework, motions} <= set(rooms)
    assert "provision.rules-1.08" in rooms[attendance].provision_ids
    assert "provision.scj-civil-pd-56-framework" in rooms[framework].provision_ids
    assert "provision.scj-civil-pd-56-5" in rooms[motions].provision_ids


def test_commercial_list_urgency_and_chambers_retrieve_shared_motion_and_bundle_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, DATES_ID, max_depth=1)

    rooms = _rooms(journey)
    urgent = "issue.toronto-time-sensitive-filing-and-urgent-judge-request"
    before_commencement = "issue.urgent-motion-before-proceeding-commencement"
    injunction = "issue.interlocutory-injunction-or-mandatory-order-motion-route"
    case_conference = "issue.rule-50-case-conference-route-agenda-and-powers"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    assert {
        DATES_ID,
        CHAMBERS_ID,
        urgent,
        before_commencement,
        injunction,
        case_conference,
        case_center,
    } <= set(rooms)
    assert "provision.rules-37.17" in rooms[before_commencement].provision_ids
    assert "provision.rules-40.01" in rooms[injunction].provision_ids
    assert "provision.rules-50.13" in rooms[case_conference].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids


def test_commercial_chambers_packet_preserves_urgent_scheduling_route(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        statement = _proposition_text(explore_issue(registry, CHAMBERS_ID))

    assert "mag.csd.to.scjcom@ontario.ca" in statement
    assert "particularly urgent chambers appointment" in statement
    assert "before or after the usual sitting day" in statement
