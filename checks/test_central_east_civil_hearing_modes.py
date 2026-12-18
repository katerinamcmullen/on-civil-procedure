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
OVERLAY_ID = "issue.central-east-civil-hearing-mode-overlay"
CHANGE_ID = "issue.central-east-hearing-mode-change-request"
PROVISION_IDS = {
    "provision.scj-central-east-pd-2-civil",
    "provision.scj-central-east-pd-3-to-7",
}
CHANGE_PROPOSITIONS = {
    (
        "proposition.central-east-prior-virtual-booking-and-judicial-"
        "direction-control-mode"
    ),
    "proposition.central-east-mode-change-request-is-early-written-and-copied",
    "proposition.central-east-late-mode-request-leaves-presumption-in-place",
}
MODE_TABLE_PROPOSITION = (
    "proposition.central-east-civil-events-have-three-presumptive-hearing-modes"
)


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


def test_central_east_mode_table_and_change_route_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        overlay = explore_issue(registry, OVERLAY_ID)
        change = explore_issue(registry, CHANGE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert "provision.scj-central-east-pd-2-civil" in {
        item.provision_id for item in overlay.provisions
    }
    assert "provision.scj-central-east-pd-3-to-7" in {
        item.provision_id for item in change.provisions
    }
    assert MODE_TABLE_PROPOSITION in _proposition_ids(overlay)
    assert (
        "proposition.provincial-hearing-mode-defaults-remain-subject-to-court-discretion"
        in _proposition_ids(overlay)
    )
    assert _proposition_ids(change) >= CHANGE_PROPOSITIONS

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_regional_mode_journey_retrieves_shared_modes_and_rule_1_08(
    ontario_registry: Path,
) -> None:
    framework = "issue.provincial-civil-hearing-mode-framework"
    conferences = "issue.provincial-conference-and-scheduling-hearing-modes"
    motions = "issue.provincial-motion-and-application-hearing-modes"
    trials = "issue.provincial-trial-and-assessment-hearing-modes"
    attendance = "issue.method-of-attendance-and-objections"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, OVERLAY_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        OVERLAY_ID,
        CHANGE_ID,
        framework,
        conferences,
        motions,
        trials,
        attendance,
    } <= set(rooms)
    assert {
        (OVERLAY_ID, PalaceRelation.PREREQUISITE_FOR, CHANGE_ID),
        (OVERLAY_ID, PalaceRelation.AFFECTS, framework),
        (OVERLAY_ID, PalaceRelation.AFFECTS, conferences),
        (OVERLAY_ID, PalaceRelation.AFFECTS, motions),
        (OVERLAY_ID, PalaceRelation.AFFECTS, trials),
        (CHANGE_ID, PalaceRelation.AFFECTS, attendance),
    } <= edges

    assert _proposition_ids(rooms[CHANGE_ID]) >= CHANGE_PROPOSITIONS
    assert (
        "proposition.provincial-hearing-mode-defaults-remain-subject-to-court-discretion"
        in (_proposition_ids(rooms[framework]))
    )
    assert (
        "proposition.provincial-conferences-and-scheduling-appearances-default-to-virtual"
        in (_proposition_ids(rooms[conferences]))
    )
    assert (
        "proposition.provincial-consent-without-notice-and-unopposed-motions-default-to-writing"
        in (_proposition_ids(rooms[motions]))
    )
    assert (
        "proposition.provincial-judge-alone-and-jury-trials-default-to-in-person"
        in (_proposition_ids(rooms[trials]))
    )
    assert "provision.rules-1.08" in rooms[attendance].provision_ids
