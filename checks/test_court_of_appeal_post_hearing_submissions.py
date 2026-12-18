from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.coa-civil-practice-direction"
ISSUE_ID = "issue.court-of-appeal-post-hearing-submissions-and-finality"
PROVISION_IDS = {f"provision.coa-civil-pd-19-{paragraph}" for paragraph in range(1, 9)}


def test_court_of_appeal_post_hearing_route_returns_each_permitted_path(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = explore_issue(registry, ISSUE_ID)

    proposition_ids = {
        proposition.proposition_id
        for group in (
            result.propositions.governing,
            result.propositions.limiting,
            result.propositions.exception,
        )
        for proposition in group
    }
    assert {item.provision_id for item in result.provisions} == PROVISION_IDS
    assert {item.authority_id for item in result.authorities} == {AUTHORITY_ID}
    assert proposition_ids == {
        "proposition.coa-post-hearing-material-is-improper-outside-stated-routes",
        "proposition.coa-may-request-post-hearing-submissions-on-a-timetable",
        "proposition.coa-new-authority-may-be-sent-without-submissions",
        "proposition.coa-submissions-on-new-authority-require-a-request",
        "proposition.coa-exceptional-under-reserve-submissions-require-permission",
        "proposition.coa-reasons-mark-finality-and-normal-supreme-court-route",
        "proposition.coa-panel-order-review-is-limited-to-rules-37-14-and-59-06",
        "proposition.coa-rule-59-06-2-motions-are-automatically-screened",
    }


def test_court_of_appeal_post_hearing_journey_reaches_each_rules_gate(
    ontario_registry: Path,
) -> None:
    appellate_review = "issue.appellate-motions-and-order-review"
    order_challenge = "issue.motion-order-challenge-forum"
    order_relief = "issue.order-amendment-variation-and-satisfaction"
    screening = "issue.facially-frivolous-vexatious-or-abusive-motions"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    contexts = {appellate_review, order_challenge, order_relief, screening}
    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert set(rooms) == {ISSUE_ID, *contexts}
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts}
    assert {room_id: set(room.provision_ids) for room_id, room in rooms.items()} == {
        ISSUE_ID: PROVISION_IDS,
        appellate_review: {"provision.rules-61.16"},
        order_challenge: {"provision.rules-37.14"},
        order_relief: {"provision.rules-59.06", "provision.rules-59.07"},
        screening: {"provision.rules-2.1.02"},
    }
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    }

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions == len(PROVISION_IDS)
