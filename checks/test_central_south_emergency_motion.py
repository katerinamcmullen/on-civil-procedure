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
ISSUE_ID = "issue.central-south-emergency-civil-motion-routing"
PROVISION_ID = "provision.scj-central-south-pd-124-to-127"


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


def test_central_south_emergency_route_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={PROVISION_ID},
        )

    assert PROVISION_ID in {item.provision_id for item in room.provisions}
    assert {
        (
            "proposition.central-south-emergency-motion-has-immediate-"
            "preservation-threshold"
        ),
        (
            "proposition.central-south-urgency-request-identifies-relief-"
            "reason-and-draft"
        ),
        "proposition.central-south-judge-triages-urgency-before-jso-materials",
    } <= _proposition_ids(room)

    assert [item.provision_id for item in authority.provisions] == [PROVISION_ID]


def test_central_south_emergency_journey_retrieves_rule_and_filing_routes(
    ontario_registry: Path,
) -> None:
    precommencement = "issue.urgent-motion-before-proceeding-commencement"
    notice = "issue.motion-notice-service-and-without-notice-orders"
    county = "issue.motion-county-and-hearing-date"
    email = "issue.provincial-email-and-in-person-filing"
    portal = "issue.civil-submissions-online-portal"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {ISSUE_ID, precommencement, notice, county, email, portal} <= set(rooms)
    assert {
        (ISSUE_ID, PalaceRelation.AFFECTS, precommencement),
        (ISSUE_ID, PalaceRelation.AFFECTS, notice),
        (ISSUE_ID, PalaceRelation.AFFECTS, county),
        (ISSUE_ID, PalaceRelation.AFFECTS, email),
        (ISSUE_ID, PalaceRelation.AFFECTS, portal),
    } <= edges

    assert "provision.rules-37.17" in rooms[precommencement].provision_ids
    assert "provision.rules-37.07" in rooms[notice].provision_ids
    assert "provision.rules-37.03" in rooms[county].provision_ids
    assert "provision.scj-civil-pd-11" in rooms[email].provision_ids
    assert "provision.rules-4.05.2" in rooms[portal].provision_ids
