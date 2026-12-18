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
ISSUE_ID = "issue.central-east-long-motion-adjournment-and-cancellation"
PROVISION_IDS = {
    "provision.scj-central-east-pd-74-to-75",
    "provision.scj-central-east-pd-76-to-78",
    "provision.scj-central-east-pd-79",
    "provision.scj-central-east-pd-80-to-83",
    "provision.scj-central-east-pd-84",
}
PROPOSITION_IDS = {
    "proposition.central-east-long-motion-adjournment-readiness-and-consequences",
    "proposition.central-east-long-motion-consent-adjournment-is-limited-and-loses-priority",
    "proposition.central-east-long-motion-opposed-adjournment-has-early-and-late-routes",
    "proposition.central-east-long-motion-late-adjournment-requires-readiness-timetable-and-costs-outlines",
    "proposition.central-east-triage-cancellation-may-carry-costs",
}


def test_central_east_long_motion_adjournment_returns_each_timing_route(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in room.provisions} >= PROVISION_IDS
    assert {
        item.proposition_id
        for item in (room.propositions.governing + room.propositions.limiting)
    } >= PROPOSITION_IDS
    assert AUTHORITY_ID in {item.authority_id for item in room.authorities}
    assert room.issue.completeness_items and room.issue.limits

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions >= len(PROVISION_IDS)


def test_long_motion_triage_traverses_to_adjournment_and_shared_rule_context(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.motion-disposition-and-expedited-proceeding",
        "issue.costs-discretion-and-factors",
        "issue.costs-materials-and-assessment-directions",
        "issue.computation-and-extension-of-time",
    }

    with Registry.open(ontario_registry) as registry:
        triage = explore_issue_journey(registry, TRIAGE_ISSUE_ID, max_depth=1)
        adjournment = explore_issue_journey(registry, ISSUE_ID, max_depth=0)

    triage_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in triage.edges
    }
    assert (
        TRIAGE_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        ISSUE_ID,
    ) in triage_edges

    rooms = {room.issue.issue_id: room for room in adjournment.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    adjournment_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in adjournment.edges
    }
    assert {
        (ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts
    } <= adjournment_edges
    assert set(rooms[ISSUE_ID].provision_ids) >= PROVISION_IDS
    assert (
        "provision.rules-37.13"
        in rooms["issue.motion-disposition-and-expedited-proceeding"].provision_ids
    )
    assert (
        "provision.rules-57.01"
        in rooms["issue.costs-materials-and-assessment-directions"].provision_ids
    )
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in adjournment.authorities}
