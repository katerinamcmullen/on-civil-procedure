from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue, explore_issue_journey
from ontario_civil_procedure.model import PalaceRelation

ISSUE_ID = "issue.central-east-short-motion-case-conference-transition"
PROVISION_ID = "provision.scj-central-east-pd-40-to-42"
PROPOSITION_IDS = {
    "proposition.central-east-mandatory-short-motion-conference-is-abolished",
    (
        "proposition.central-east-prebooked-conference-has-consent-"
        "cancellation-or-conversion"
    ),
    "proposition.central-east-transition-conference-needs-timely-aide-memoire",
    (
        "proposition.central-east-transition-conference-default-controls-"
        "hearing-and-costs"
    ),
    "proposition.central-east-transition-list-parties-join-at-nine-thirty",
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


def test_short_motion_case_conference_transition_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)

    assert PROVISION_ID in {item.provision_id for item in room.provisions}
    assert _proposition_ids(room) >= PROPOSITION_IDS

    propositions = {
        proposition.proposition_id: proposition.statement
        for proposition in (room.propositions.governing + room.propositions.limiting)
    }
    assert (
        "15 business days"
        in propositions[
            "proposition.central-east-prebooked-conference-has-consent-"
            "cancellation-or-conversion"
        ]
    )
    assert (
        "one double-spaced page"
        in propositions[
            "proposition.central-east-transition-conference-needs-timely-aide-memoire"
        ]
    )
    assert (
        "defaulting party"
        in propositions[
            "proposition.central-east-transition-conference-default-controls-"
            "hearing-and-costs"
        ]
    )
    assert (
        "9:30 a.m."
        in propositions[
            "proposition.central-east-transition-list-parties-join-at-nine-thirty"
        ]
    )


def test_transition_journey_retrieves_short_motion_and_shared_context(
    ontario_registry: Path,
) -> None:
    short_motion = "issue.central-east-short-motion-and-application"
    case_conference = "issue.central-east-civil-case-conference-request-and-readiness"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    time = "issue.computation-and-extension-of-time"
    costs = "issue.costs-discretion-and-factors"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {ISSUE_ID, short_motion, case_conference, case_center, time, costs} <= set(
        rooms
    )
    assert {
        (ISSUE_ID, PalaceRelation.ALTERNATIVE_TO, short_motion),
        (ISSUE_ID, PalaceRelation.AFFECTS, case_conference),
        (ISSUE_ID, PalaceRelation.AFFECTS, case_center),
        (ISSUE_ID, PalaceRelation.AFFECTS, time),
        (ISSUE_ID, PalaceRelation.AFFECTS, costs),
    } <= edges

    assert _proposition_ids(rooms[ISSUE_ID]) >= PROPOSITION_IDS
    assert "provision.scj-central-east-pd-43-to-47" in rooms[short_motion].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids
    assert "provision.rules-57.01" in rooms[costs].provision_ids
