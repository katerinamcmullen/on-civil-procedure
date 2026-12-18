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
READINESS_ISSUE_ID = (
    "issue.central-east-pretrial-attendance-report-and-expert-readiness"
)
ISSUE_ID = "issue.central-east-pretrial-memoranda-and-confirmation"
PROVISION_ID = "provision.scj-central-east-pd-127-to-131"
PROPOSITION_IDS = {
    "proposition.central-east-pretrial-memo-filing-waits-for-granted-request",
    "proposition.central-east-pretrial-memo-has-fifteen-page-and-no-email-boundaries",
    "proposition.central-east-pretrial-memo-and-confirmation-follow-filing-then-upload-sequence",
    "proposition.central-east-noncompliant-pretrial-memo-is-not-accepted",
}


def test_central_east_pretrial_memoranda_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={PROVISION_ID},
        )

    propositions = room.propositions.governing + room.propositions.limiting
    assert PROVISION_ID in {item.provision_id for item in room.provisions}
    assert {item.proposition_id for item in propositions} >= PROPOSITION_IDS
    boundaries = next(
        item
        for item in room.propositions.limiting
        if item.proposition_id.endswith("fifteen-page-and-no-email-boundaries")
    )
    assert "fifteen pages" in boundaries.statement
    assert "must not be emailed" in boundaries.statement
    sequence = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("filing-then-upload-sequence")
    )
    assert "once accepted" in sequence.statement
    assert "no later than five days" in sequence.statement
    assert [item.provision_id for item in authority.provisions] == [PROVISION_ID]


def test_pretrial_memoranda_traverse_filing_case_center_and_prior_readiness(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.provincial-civil-practice-direction-filing-boundary",
        "issue.civil-submissions-online-portal",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.computation-and-extension-of-time",
    }

    with Registry.open(ontario_registry) as registry:
        memoranda = explore_issue_journey(registry, ISSUE_ID, max_depth=0)
        readiness = explore_issue_journey(registry, READINESS_ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in memoranda.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in memoranda.edges
    }
    filing = rooms["issue.provincial-civil-practice-direction-filing-boundary"]
    assert (
        "proposition.case-center-upload-is-not-filing-and-ordinarily-requires-prior-filing"
        in {item.proposition_id for item in filing.propositions.governing}
    )
    portal = rooms["issue.civil-submissions-online-portal"]
    assert "provision.rules-4.05.2" in portal.provision_ids
    assert (
        "provision.rules-4.05.3"
        in rooms["issue.case-center-scope-uploads-and-deadlines"].provision_ids
    )

    assert (
        READINESS_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in readiness.edges
    }
