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
TRIAGE_ISSUE_ID = "issue.central-east-long-motion-triage-and-readiness"
ISSUE_ID = "issue.central-east-urgent-motion-and-application-scheduling"
PROVISION_ID = "provision.scj-central-east-pd-96-to-99"
PROPOSITION_IDS = {
    "proposition.central-east-urgent-date-request-carries-six-substantive-items",
    "proposition.central-east-triage-judge-selects-early-date-or-running-list",
}


def test_central_east_urgent_scheduling_returns_request_and_decision_routes(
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
        item.proposition_id for item in room.propositions.governing
    } >= PROPOSITION_IDS
    request = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("six-substantive-items")
    )
    assert all(
        term in request.statement
        for term in (
            "urgent",
            "relief",
            "notice",
            "ready",
            "time estimate",
            "draft order",
        )
    )
    assert room.issue.completeness_items and room.issue.limits

    assert [item.provision_id for item in authority.provisions] == [PROVISION_ID]


def test_urgent_scheduling_is_an_alternative_with_shared_rule_context(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.urgent-motion-before-proceeding-commencement",
        "issue.motion-notice-service-and-without-notice-orders",
        "issue.application-place-date-and-counterapplication",
        "issue.motion-county-and-hearing-date",
        "issue.provincial-hearing-time-estimate-consequences",
    }

    with Registry.open(ontario_registry) as registry:
        triage = explore_issue_journey(registry, TRIAGE_ISSUE_ID, max_depth=1)
        urgent = explore_issue_journey(registry, ISSUE_ID, max_depth=0)

    triage_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in triage.edges
    }
    assert (TRIAGE_ISSUE_ID, PalaceRelation.ALTERNATIVE_TO, ISSUE_ID) in triage_edges

    rooms = {room.issue.issue_id: room for room in urgent.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in urgent.edges
    }
    assert (
        "provision.rules-37.17"
        in rooms["issue.urgent-motion-before-proceeding-commencement"].provision_ids
    )
    assert (
        "provision.rules-37.07"
        in rooms["issue.motion-notice-service-and-without-notice-orders"].provision_ids
    )
    assert (
        "provision.rules-38.03"
        in rooms["issue.application-place-date-and-counterapplication"].provision_ids
    )
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    } <= {item.authority_id for item in urgent.authorities}
