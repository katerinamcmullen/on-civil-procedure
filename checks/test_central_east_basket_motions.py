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
ELIGIBILITY_ID = "issue.central-east-basket-motion-eligibility-and-filing"
REVIEW_ID = "issue.central-east-basket-motion-review-and-escalation"
PROVISION_ID = "provision.scj-central-east-pd-34-to-39"
ELIGIBILITY_PROPOSITIONS = {
    "proposition.central-east-simple-matters-use-basket-motion-with-draft-order",
    "proposition.central-east-opposed-or-uncertain-motion-does-not-use-basket-route",
    (
        "proposition.central-east-basket-motion-uses-court-office-not-"
        "direct-judicial-delivery"
    ),
    "proposition.central-east-basket-motion-skips-case-center",
}
REVIEW_PROPOSITIONS = {
    (
        "proposition.central-east-mislisted-basket-motion-is-redirected-and-"
        "may-attract-costs"
    ),
    (
        "proposition.central-east-basket-review-may-require-submissions-"
        "notice-or-oral-hearing"
    ),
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


def test_central_east_basket_motion_routes_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        eligibility = explore_issue(registry, ELIGIBILITY_ID)
        review = explore_issue(registry, REVIEW_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={PROVISION_ID},
        )

    assert _proposition_ids(eligibility) >= ELIGIBILITY_PROPOSITIONS
    assert _proposition_ids(review) >= REVIEW_PROPOSITIONS
    assert {item.provision_id for item in eligibility.provisions} >= {PROVISION_ID}
    assert {item.provision_id for item in review.provisions} >= {PROVISION_ID}

    provision = authority.provisions[0]
    assert provision.provision_id == PROVISION_ID


def test_basket_motion_journey_retrieves_route_exclusions_and_shared_law(
    ontario_registry: Path,
) -> None:
    expected_rooms = {
        ELIGIBILITY_ID,
        REVIEW_ID,
        "issue.central-east-short-motion-and-application",
        "issue.written-motion-routes-and-response",
        "issue.provincial-civil-practice-direction-filing-boundary",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.motion-disposition-and-expedited-proceeding",
        "issue.costs-discretion-and-factors",
        "issue.motion-public-access-and-private-hearing-routes",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ELIGIBILITY_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert expected_rooms <= set(rooms)
    assert {
        (ELIGIBILITY_ID, PalaceRelation.PREREQUISITE_FOR, REVIEW_ID),
        (
            ELIGIBILITY_ID,
            PalaceRelation.ALTERNATIVE_TO,
            "issue.central-east-short-motion-and-application",
        ),
        (
            ELIGIBILITY_ID,
            PalaceRelation.AFFECTS,
            "issue.written-motion-routes-and-response",
        ),
        (
            ELIGIBILITY_ID,
            PalaceRelation.AFFECTS,
            "issue.provincial-civil-practice-direction-filing-boundary",
        ),
        (
            ELIGIBILITY_ID,
            PalaceRelation.AFFECTS,
            "issue.case-center-scope-uploads-and-deadlines",
        ),
        (
            REVIEW_ID,
            PalaceRelation.AFFECTS,
            "issue.motion-disposition-and-expedited-proceeding",
        ),
        (
            REVIEW_ID,
            PalaceRelation.AFFECTS,
            "issue.costs-discretion-and-factors",
        ),
        (
            REVIEW_ID,
            PalaceRelation.AFFECTS,
            "issue.motion-public-access-and-private-hearing-routes",
        ),
    } <= edges

    assert _proposition_ids(rooms[ELIGIBILITY_ID]) >= ELIGIBILITY_PROPOSITIONS
    assert _proposition_ids(rooms[REVIEW_ID]) >= REVIEW_PROPOSITIONS
    assert (
        "provision.rules-37.12.1"
        in rooms["issue.written-motion-routes-and-response"].provision_ids
    )
    assert (
        "provision.rules-4.05.3"
        in rooms["issue.case-center-scope-uploads-and-deadlines"].provision_ids
    )
    assert (
        "provision.rules-37.13"
        in rooms["issue.motion-disposition-and-expedited-proceeding"].provision_ids
    )
    assert (
        "provision.rules-57.01"
        in rooms["issue.costs-discretion-and-factors"].provision_ids
    )
    assert (
        "provision.rules-37.11"
        in rooms["issue.motion-public-access-and-private-hearing-routes"].provision_ids
    )
