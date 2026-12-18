from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue, explore_issue_journey
from ontario_civil_procedure.model import PalaceRelation

ISSUE_ID = "issue.central-east-agreed-written-motion-routing"
PROVISION_ID = "provision.scj-central-east-pd-29-to-31"
PROPOSITION_IDS = {
    "proposition.central-east-agreed-written-motion-needs-timetable-and-complete-filing",
    "proposition.central-east-agreed-written-motion-skips-case-center-and-goes-to-judge",
}


def test_central_east_agreed_written_motion_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)

    assert PROVISION_ID in {item.provision_id for item in room.provisions}
    assert {
        item.proposition_id for item in room.propositions.governing
    } >= PROPOSITION_IDS
    filing = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("timetable-and-complete-filing")
    )
    assert "every interested party agrees" in filing.statement
    assert "agree on a timetable" in filing.statement
    route = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("skips-case-center-and-goes-to-judge")
    )
    assert "does not require Case Center upload" in route.statement
    assert "presiding judge" in route.statement


def test_central_east_written_motion_reuses_rule_37_and_filing_context(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.written-motion-routes-and-response",
        "issue.provincial-motion-and-application-hearing-modes",
        "issue.provincial-civil-practice-direction-filing-boundary",
        "issue.case-center-scope-uploads-and-deadlines",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=0)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    written = rooms["issue.written-motion-routes-and-response"]
    assert "provision.rules-37.12.1" in written.provision_ids
    assert {
        "proposition.consent-unopposed-and-without-notice-motions-may-proceed-in-writing",
        "proposition.written-motion-respondent-has-four-options-within-ten-days",
    } <= {
        item.proposition_id
        for item in (
            written.propositions.governing
            + written.propositions.limiting
            + written.propositions.exception
        )
    }
