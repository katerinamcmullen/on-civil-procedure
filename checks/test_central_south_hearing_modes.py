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
OVERLAY_ID = "issue.central-south-civil-hearing-mode-overlay"
CHANGE_ID = "issue.central-south-hearing-mode-change-request"
PROVISION_IDS = {
    "provision.scj-central-south-pd-1-civil",
    "provision.scj-central-south-pd-2-to-3",
    "provision.scj-central-south-pd-8-to-10",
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


def test_central_south_mode_overlay_and_change_route_are_grounded(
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

    assert "provision.scj-central-south-pd-1-civil" in {
        item.provision_id for item in overlay.provisions
    }
    assert {
        "provision.scj-central-south-pd-2-to-3",
        "provision.scj-central-south-pd-8-to-10",
    } <= {item.provision_id for item in change.provisions}
    assert {
        "proposition.central-south-mode-change-has-early-and-fourteen-day-limits",
        (
            "proposition.central-south-mode-change-request-is-written-copied-"
            "and-reviewed"
        ),
        "proposition.central-south-mode-change-remains-discretionary",
        "proposition.central-south-late-mode-request-leaves-presumption-in-place",
    } <= _proposition_ids(change)
    assert (
        "proposition.provincial-hearing-mode-defaults-remain-subject-to-court-discretion"
        in _proposition_ids(overlay)
    )

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_central_south_mode_journey_retrieves_shared_framework_and_rule(
    ontario_registry: Path,
) -> None:
    framework = "issue.provincial-civil-hearing-mode-framework"
    conferences = "issue.provincial-conference-and-scheduling-hearing-modes"
    motions = "issue.provincial-motion-and-application-hearing-modes"
    trials = "issue.provincial-trial-and-assessment-hearing-modes"
    attendance = "issue.method-of-attendance-and-objections"
    time = "issue.computation-and-extension-of-time"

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
        time,
    } <= set(rooms)
    assert {
        (OVERLAY_ID, PalaceRelation.PREREQUISITE_FOR, CHANGE_ID),
        (OVERLAY_ID, PalaceRelation.AFFECTS, framework),
        (OVERLAY_ID, PalaceRelation.AFFECTS, conferences),
        (OVERLAY_ID, PalaceRelation.AFFECTS, motions),
        (OVERLAY_ID, PalaceRelation.AFFECTS, trials),
        (CHANGE_ID, PalaceRelation.AFFECTS, attendance),
        (CHANGE_ID, PalaceRelation.AFFECTS, time),
    } <= edges

    assert "provision.rules-1.08" in rooms[attendance].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids
    assert "provision.scj-civil-pd-56-framework" in rooms[framework].provision_ids
