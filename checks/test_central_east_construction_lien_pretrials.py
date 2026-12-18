from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-central-east-consolidated-practice-direction"
PURPOSE_ID = "issue.central-east-construction-lien-pretrial-purpose-and-mode"
TIMETABLE_ID = "issue.central-east-construction-lien-timetable-pretrial"
PROVISION_IDS = {
    "provision.scj-central-east-pd-161-to-163",
    "provision.scj-central-east-pd-164-to-170",
}
PURPOSE_PROPOSITIONS = {
    (
        "proposition.central-east-construction-lien-pretrial-defaults-video-"
        "with-in-person-request"
    ),
    (
        "proposition.central-east-construction-lien-pretrial-promotes-"
        "summary-readiness-with-costs"
    ),
    "proposition.central-east-construction-lien-ready-action-gets-trial-or-triage",
}
TIMETABLE_PROPOSITIONS = {
    "proposition.central-east-construction-lien-timetable-order-has-two-routes",
    (
        "proposition.central-east-construction-lien-initial-timetable-"
        "pretrial-handles-disputed-and-consent-routes"
    ),
    (
        "proposition.central-east-construction-lien-consent-allows-one-"
        "lawyer-and-optional-clients"
    ),
    (
        "proposition.central-east-construction-lien-timetable-pretrial-"
        "needs-listed-materials"
    ),
    (
        "proposition.central-east-construction-lien-timetable-request-needs-"
        "notice-of-trial-service-proof"
    ),
    ("proposition.central-east-construction-lien-may-skip-initial-timetable-pretrial"),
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


def test_construction_lien_purpose_and_timetable_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        purpose = explore_issue(registry, PURPOSE_ID)
        timetable = explore_issue(registry, TIMETABLE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert _proposition_ids(purpose) >= PURPOSE_PROPOSITIONS
    assert _proposition_ids(timetable) >= TIMETABLE_PROPOSITIONS
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_construction_lien_journey_retrieves_shared_court_practice_law(
    ontario_registry: Path,
) -> None:
    modes = "issue.provincial-conference-and-scheduling-hearing-modes"
    calendly = "issue.central-east-calendly-civil-scheduling"
    triage = "issue.central-east-triage-court-scope-and-location"
    costs = "issue.costs-discretion-and-factors"
    trial_list = "issue.trial-list-placement-readiness-and-progression"
    filing = "issue.provincial-civil-practice-direction-filing-boundary"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    time = "issue.computation-and-extension-of-time"
    contexts = {
        modes,
        calendly,
        triage,
        costs,
        trial_list,
        filing,
        case_center,
        time,
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, PURPOSE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {PURPOSE_ID, TIMETABLE_ID, *contexts} <= set(rooms)
    assert (
        PURPOSE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        TIMETABLE_ID,
    ) in edges
    assert {
        (PURPOSE_ID, PalaceRelation.AFFECTS, issue_id)
        for issue_id in {modes, calendly, triage, costs, trial_list}
    } <= edges
    assert {
        (TIMETABLE_ID, PalaceRelation.AFFECTS, issue_id)
        for issue_id in {filing, case_center, time}
    } <= edges

    assert _proposition_ids(rooms[PURPOSE_ID]) >= PURPOSE_PROPOSITIONS
    assert _proposition_ids(rooms[TIMETABLE_ID]) >= TIMETABLE_PROPOSITIONS
    assert "provision.scj-civil-pd-56-1-to-4" in rooms[modes].provision_ids
    assert (
        "provision.scj-central-east-pd-21-to-24-civil" in rooms[calendly].provision_ids
    )
    assert "provision.scj-central-east-pd-142-to-144" in rooms[triage].provision_ids
    assert "provision.rules-57.01" in rooms[costs].provision_ids
    assert "provision.rules-48.05" in rooms[trial_list].provision_ids
    assert "provision.scj-civil-pd-2" in rooms[filing].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids
