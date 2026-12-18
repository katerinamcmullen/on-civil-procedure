from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue, explore_issue_journey
from ontario_civil_procedure.model import PalaceRelation

ISSUE_ID = "issue.central-east-rule-7-submission-and-hearing-mode"
PROVISION_ID = "provision.scj-central-east-pd-32-to-33"
PROPOSITION_IDS = {
    "proposition.central-east-rule-7-matter-is-clearly-identified-and-filed-in-writing",
    "proposition.central-east-rule-7-in-person-request-goes-through-local-trial-coordinator",
    "proposition.central-east-written-rule-7-matter-skips-case-center",
}


def test_central_east_rule_7_submission_route_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)

    assert PROVISION_ID in {item.provision_id for item in room.provisions}
    assert {
        item.proposition_id for item in room.propositions.governing
    } >= PROPOSITION_IDS
    submission = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("identified-and-filed-in-writing")
    )
    assert "party under disability" in submission.statement
    assert "clearly identified" in submission.statement
    request = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("local-trial-coordinator")
    )
    assert "in-person hearing" in request.statement
    assert "appropriate judge" in request.statement


def test_central_east_rule_7_route_reuses_approval_and_filing_context(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.settlement-approval-for-party-under-disability",
        "issue.disability-settlement-approval-materials-and-confidentiality",
        "issue.disability-settlement-written-hearing-and-public-office-report",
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
    approval = rooms["issue.settlement-approval-for-party-under-disability"]
    assert "provision.rules-7.08" in approval.provision_ids
    assert {
        "proposition.disability-settlement-or-consent-judgment-requires-judge-approval",
        "proposition.litigation-guardian-may-seek-settlement-approval-without-notice-subject-to-judge",
    } <= {
        item.proposition_id
        for item in (
            approval.propositions.governing
            + approval.propositions.limiting
            + approval.propositions.exception
        )
    }
    materials = rooms[
        "issue.disability-settlement-approval-materials-and-confidentiality"
    ]
    assert (
        "proposition.unredacted-settlement-material-goes-to-judge-not-court-file"
        in {item.proposition_id for item in materials.propositions.governing}
    )
