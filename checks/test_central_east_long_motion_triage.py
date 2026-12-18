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
ISSUE_ID = "issue.central-east-long-motion-triage-and-readiness"
SHORT_ISSUE_ID = "issue.central-east-short-motion-and-application"
PROVISION_IDS = {
    "provision.scj-central-east-pd-60",
    "provision.scj-central-east-pd-existing-running-list",
    "provision.scj-central-east-pd-61-to-65",
    "provision.scj-central-east-pd-66",
    "provision.scj-central-east-pd-67-to-70",
    "provision.scj-central-east-pd-71-to-73",
}
PROPOSITION_IDS = {
    "proposition.central-east-over-one-hour-matters-use-long-motion-triage",
    "proposition.central-east-long-motion-is-in-person-unless-judge-specifies",
    "proposition.central-east-existing-running-list-requires-new-triage-date",
    "proposition.central-east-long-motion-triage-requires-filed-complete-ready-materials",
    "proposition.central-east-long-application-starts-with-triage-date",
    "proposition.central-east-long-motion-triage-route-depends-on-opposition",
    "proposition.central-east-long-motion-timetable-disagreement-goes-to-civil-conference",
}


def test_central_east_long_motion_room_returns_triage_and_readiness_direction(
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


def test_short_motion_boundary_traverses_to_long_triage_and_common_rules(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.method-of-attendance-and-objections",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.provincial-hearing-time-estimate-consequences",
        "issue.motion-county-and-hearing-date",
        "issue.summary-judgment-movants-timing-and-scope",
        "issue.computation-and-extension-of-time",
        "issue.application-originating-process-and-statutory-route",
        "issue.rule-50-case-conference-route-agenda-and-powers",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, SHORT_ISSUE_ID, max_depth=2)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    summary_judgment = "issue.summary-judgment-movants-timing-and-scope"
    returned_contexts = contexts - {summary_judgment}
    assert {SHORT_ISSUE_ID, ISSUE_ID, *returned_contexts} <= set(rooms)
    assert summary_judgment in journey.continuation_issue_ids
    assert journey.truncated
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (SHORT_ISSUE_ID, PalaceRelation.ALTERNATIVE_TO, ISSUE_ID) in edges
    assert {
        (ISSUE_ID, PalaceRelation.AFFECTS, context) for context in returned_contexts
    } <= edges
    assert set(rooms[ISSUE_ID].provision_ids) >= PROVISION_IDS
    assert {"provision.rules-37.03", "provision.rules-37.05"} <= set(
        rooms["issue.motion-county-and-hearing-date"].provision_ids
    )
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    } <= {item.authority_id for item in journey.authorities}
