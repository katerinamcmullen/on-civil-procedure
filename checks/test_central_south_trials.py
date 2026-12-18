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
ROOT_ID = "issue.central-south-trial-classification-and-set-down"
SHORT_SCHEDULING_ID = "issue.central-south-short-trial-scheduling-court"
SHORT_READINESS_ID = "issue.central-south-short-trial-readiness-and-adjournment"
LONG_ID = "issue.central-south-long-trial-assignment-and-adjournment"
RESTORATION_ID = "issue.central-south-trial-list-restoration"
ROOM_PROVISIONS = {
    ROOT_ID: "provision.scj-central-south-pd-165-to-167",
    SHORT_SCHEDULING_ID: "provision.scj-central-south-pd-168-to-175",
    SHORT_READINESS_ID: "provision.scj-central-south-pd-176-to-181",
    LONG_ID: "provision.scj-central-south-pd-182-to-188",
    RESTORATION_ID: "provision.scj-central-south-pd-189",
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


def test_central_south_trial_stages_are_individually_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        rooms = {
            issue_id: explore_issue(registry, issue_id) for issue_id in ROOM_PROVISIONS
        }
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=set(ROOM_PROVISIONS.values()),
        )

    for issue_id, provision_id in ROOM_PROVISIONS.items():
        assert provision_id in {
            item.provision_id for item in rooms[issue_id].provisions
        }

    assert {
        "proposition.central-south-trial-record-sets-down-action",
        "proposition.central-south-twenty-day-boundary-routes-trials",
    } <= _proposition_ids(rooms[ROOT_ID])
    assert {
        "proposition.central-south-short-trial-notice-precedes-date-canvass",
        "proposition.central-south-short-trial-agreement-uses-consent-route",
        (
            "proposition.central-south-short-trial-disagreement-requires-"
            "virtual-scheduling-court"
        ),
    } <= _proposition_ids(rooms[SHORT_SCHEDULING_ID])
    assert {
        (
            "proposition.central-south-trial-sittings-require-readiness-and-"
            "status-updates"
        ),
        ("proposition.central-south-short-trial-adjournment-needs-judicial-order"),
        "proposition.central-south-four-courthouses-use-trial-readiness-court",
    } <= _proposition_ids(rooms[SHORT_READINESS_ID])
    assert {
        ("proposition.central-south-over-twenty-day-trial-has-three-referral-routes"),
        (
            "proposition.central-south-long-trial-intake-leads-to-rsj-"
            "assignment-conference"
        ),
        ("proposition.central-south-fixed-long-trial-has-strict-adjournment-route"),
    } <= _proposition_ids(rooms[LONG_ID])
    assert {
        (
            "proposition.central-south-restoration-needs-rule-48-11-motion-"
            "affidavit-and-order"
        ),
        ("proposition.central-south-restoration-order-routes-next-scheduling-step"),
    } <= _proposition_ids(rooms[RESTORATION_ID])

    assert {item.provision_id for item in authority.provisions} == set(
        ROOM_PROVISIONS.values()
    )


def test_trial_classification_traverses_short_and_long_routes_with_rules(
    ontario_registry: Path,
) -> None:
    set_down = "issue.trial-set-down-eligibility"
    trial_record = "issue.trial-record-content-certificate-and-updates"
    record_service = "issue.trial-record-service-filing-and-transfer"
    trial_list = "issue.trial-list-placement-readiness-and-progression"
    adjournment = "issue.trial-attendance-and-adjournment"
    case_conference = "issue.rule-50-case-conference-route-agenda-and-powers"
    time = "issue.computation-and-extension-of-time"
    costs = "issue.costs-discretion-and-factors"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ROOT_ID, max_depth=2)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        ROOT_ID,
        SHORT_SCHEDULING_ID,
        SHORT_READINESS_ID,
        LONG_ID,
        set_down,
        trial_record,
        record_service,
        trial_list,
        adjournment,
        case_conference,
        time,
        costs,
    } <= set(rooms)
    assert {
        (ROOT_ID, PalaceRelation.PREREQUISITE_FOR, SHORT_SCHEDULING_ID),
        (ROOT_ID, PalaceRelation.PREREQUISITE_FOR, LONG_ID),
        (
            SHORT_SCHEDULING_ID,
            PalaceRelation.PREREQUISITE_FOR,
            SHORT_READINESS_ID,
        ),
        (ROOT_ID, PalaceRelation.AFFECTS, set_down),
        (ROOT_ID, PalaceRelation.AFFECTS, trial_record),
        (ROOT_ID, PalaceRelation.AFFECTS, record_service),
        (SHORT_READINESS_ID, PalaceRelation.AFFECTS, trial_list),
        (SHORT_READINESS_ID, PalaceRelation.AFFECTS, adjournment),
        (SHORT_READINESS_ID, PalaceRelation.AFFECTS, case_conference),
        (LONG_ID, PalaceRelation.AFFECTS, time),
        (LONG_ID, PalaceRelation.AFFECTS, costs),
    } <= edges

    assert "provision.rules-48.01" in rooms[set_down].provision_ids
    assert "provision.rules-48.03" in rooms[trial_record].provision_ids
    assert "provision.rules-48.02" in rooms[record_service].provision_ids
    assert "provision.rules-48.07" in rooms[trial_list].provision_ids
    assert "provision.rules-52.02" in rooms[adjournment].provision_ids
    assert "provision.rules-50.13" in rooms[case_conference].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids
    assert "provision.rules-57.01" in rooms[costs].provision_ids


def test_trial_list_restoration_retrieves_rule_and_both_regional_destinations(
    ontario_registry: Path,
) -> None:
    rule = "issue.trial-list-carryover-and-relisting-after-strike"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, RESTORATION_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {RESTORATION_ID, rule, SHORT_SCHEDULING_ID, LONG_ID} <= set(rooms)
    assert {
        (RESTORATION_ID, PalaceRelation.AFFECTS, rule),
        (RESTORATION_ID, PalaceRelation.AFFECTS, SHORT_SCHEDULING_ID),
        (RESTORATION_ID, PalaceRelation.AFFECTS, LONG_ID),
    } <= edges
    assert "provision.rules-48.11" in rooms[rule].provision_ids
    assert (
        ROOM_PROVISIONS[SHORT_SCHEDULING_ID] in rooms[SHORT_SCHEDULING_ID].provision_ids
    )
    assert ROOM_PROVISIONS[LONG_ID] in rooms[LONG_ID].provision_ids
