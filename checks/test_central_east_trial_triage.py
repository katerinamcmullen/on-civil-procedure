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
READINESS_ID = "issue.central-east-trial-date-readiness-and-fixed-date-route"
SCOPE_ID = "issue.central-east-triage-court-scope-and-location"
BOOKING_ID = "issue.central-east-triage-court-booking-materials-and-cancellation"
PROVISION_IDS = {
    "provision.scj-central-east-pd-139-to-141",
    "provision.scj-central-east-pd-142-to-144",
    "provision.scj-central-east-pd-145-to-151",
}
ROOM_PROPOSITIONS = {
    READINESS_ID: {
        "proposition.central-east-pretrial-readiness-controls-trial-date-route",
        (
            "proposition.central-east-over-four-week-trial-needs-written-"
            "fixed-date-request"
        ),
    },
    SCOPE_ID: {
        "proposition.central-east-triage-court-is-tuesday-virtual-and-five-minute",
        "proposition.central-east-triage-court-handles-listed-scheduling-matters",
        ("proposition.central-east-triage-court-canvasses-region-wide-trial-location"),
    },
    BOOKING_ID: {
        "proposition.central-east-triage-booking-notifies-all-parties",
        (
            "proposition.central-east-triage-needs-filed-memorandum-and-"
            "uploaded-trial-record"
        ),
        "proposition.central-east-triage-court-needs-no-gown",
        "proposition.central-east-triage-cancellation-needs-all-party-agreement",
    },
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


def test_central_east_trial_triage_stages_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        rooms = {
            issue_id: explore_issue(registry, issue_id)
            for issue_id in ROOM_PROPOSITIONS
        }
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    for issue_id, proposition_ids in ROOM_PROPOSITIONS.items():
        assert proposition_ids <= _proposition_ids(rooms[issue_id])

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_trial_date_journey_retrieves_triage_and_shared_rule_context(
    ontario_registry: Path,
) -> None:
    action_pretrial = "issue.action-pretrial-conference-scheduling"
    trial_list = "issue.trial-list-placement-readiness-and-progression"
    calendly = "issue.central-east-calendly-civil-scheduling"
    long_motion = "issue.central-east-long-motion-triage-and-readiness"
    filing = "issue.provincial-civil-practice-direction-filing-boundary"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    trial_record = "issue.trial-record-content-certificate-and-updates"
    time = "issue.computation-and-extension-of-time"
    contexts = {
        action_pretrial,
        trial_list,
        calendly,
        long_motion,
        filing,
        case_center,
        trial_record,
        time,
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, READINESS_ID, max_depth=2)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {READINESS_ID, SCOPE_ID, BOOKING_ID, *contexts} <= set(rooms)
    assert {
        (READINESS_ID, PalaceRelation.PREREQUISITE_FOR, SCOPE_ID),
        (SCOPE_ID, PalaceRelation.PREREQUISITE_FOR, BOOKING_ID),
        (READINESS_ID, PalaceRelation.AFFECTS, action_pretrial),
        (READINESS_ID, PalaceRelation.AFFECTS, trial_list),
        (SCOPE_ID, PalaceRelation.AFFECTS, calendly),
        (SCOPE_ID, PalaceRelation.AFFECTS, long_motion),
        (BOOKING_ID, PalaceRelation.AFFECTS, filing),
        (BOOKING_ID, PalaceRelation.AFFECTS, case_center),
        (BOOKING_ID, PalaceRelation.AFFECTS, trial_record),
        (BOOKING_ID, PalaceRelation.AFFECTS, time),
    } <= edges

    for issue_id, proposition_ids in ROOM_PROPOSITIONS.items():
        assert proposition_ids <= _proposition_ids(rooms[issue_id])
    assert "provision.rules-50.02" in rooms[action_pretrial].provision_ids
    assert "provision.rules-48.05" in rooms[trial_list].provision_ids
    assert (
        "provision.scj-central-east-pd-21-to-24-civil" in rooms[calendly].provision_ids
    )
    assert "provision.scj-central-east-pd-60" in rooms[long_motion].provision_ids
    assert "provision.scj-civil-pd-2" in rooms[filing].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
    assert "provision.rules-48.03" in rooms[trial_record].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids
