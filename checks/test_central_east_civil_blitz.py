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
CALENDAR_ID = "issue.central-east-civil-blitz-calendar-priority-and-location"
READINESS_ID = "issue.central-east-civil-blitz-readiness-adjournment-and-notice"
PROVISION_IDS = {
    "provision.scj-central-east-pd-152-to-157-civil",
    "provision.scj-central-east-pd-158-to-160",
}
CALENDAR_PROPOSITIONS = {
    "proposition.central-east-civil-blitz-has-january-and-september-sittings",
    (
        "proposition.central-east-repeated-trial-commitment-conflict-needs-"
        "exceptional-circumstances"
    ),
    "proposition.central-east-civil-blitz-orders-cases-by-age-and-carryover",
    "proposition.central-east-civil-blitz-may-use-another-regional-courthouse",
}
READINESS_PROPOSITIONS = {
    "proposition.central-east-civil-blitz-listing-deems-trial-ready",
    "proposition.central-east-civil-blitz-adjournment-route-depends-on-request",
    "proposition.central-east-civil-blitz-public-list-replaces-direct-notice",
    "proposition.central-east-civil-blitz-special-inquiry-goes-to-local-coordinator",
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


def test_central_east_civil_blitz_routes_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        calendar = explore_issue(registry, CALENDAR_ID)
        readiness = explore_issue(registry, READINESS_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert _proposition_ids(calendar) >= CALENDAR_PROPOSITIONS
    assert _proposition_ids(readiness) >= READINESS_PROPOSITIONS
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_civil_blitz_journey_retrieves_trial_list_adjournment_and_triage_law(
    ontario_registry: Path,
) -> None:
    trial_list = "issue.trial-list-placement-readiness-and-progression"
    carryover = "issue.trial-list-carryover-and-relisting-after-strike"
    modes = "issue.provincial-trial-and-assessment-hearing-modes"
    triage = "issue.central-east-triage-court-scope-and-location"
    attendance = "issue.trial-attendance-and-adjournment"
    calendly = "issue.central-east-calendly-civil-scheduling"
    contexts = {trial_list, carryover, modes, triage, attendance, calendly}

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CALENDAR_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {CALENDAR_ID, READINESS_ID, *contexts} <= set(rooms)
    assert {
        (CALENDAR_ID, PalaceRelation.PREREQUISITE_FOR, READINESS_ID),
        (CALENDAR_ID, PalaceRelation.AFFECTS, trial_list),
        (CALENDAR_ID, PalaceRelation.AFFECTS, carryover),
        (CALENDAR_ID, PalaceRelation.AFFECTS, modes),
        (CALENDAR_ID, PalaceRelation.AFFECTS, triage),
        (READINESS_ID, PalaceRelation.AFFECTS, attendance),
        (READINESS_ID, PalaceRelation.AFFECTS, trial_list),
        (READINESS_ID, PalaceRelation.AFFECTS, triage),
        (READINESS_ID, PalaceRelation.AFFECTS, calendly),
    } <= edges

    assert _proposition_ids(rooms[CALENDAR_ID]) >= CALENDAR_PROPOSITIONS
    assert _proposition_ids(rooms[READINESS_ID]) >= READINESS_PROPOSITIONS
    assert "provision.rules-48.05" in rooms[trial_list].provision_ids
    assert "provision.rules-48.10" in rooms[carryover].provision_ids
    assert "provision.scj-civil-pd-56-8-to-9" in rooms[modes].provision_ids
    assert "provision.scj-central-east-pd-142-to-144" in rooms[triage].provision_ids
    assert "provision.rules-52.02" in rooms[attendance].provision_ids
    assert (
        "provision.scj-central-east-pd-21-to-24-civil" in rooms[calendly].provision_ids
    )
