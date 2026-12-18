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
ISSUE_ID = "issue.central-south-filing-and-case-center-overlay"
PROVISION_IDS = {
    "provision.scj-central-south-pd-11-to-13",
    "provision.scj-central-south-pd-122-to-123",
}
CASE_CENTER_PROPOSITIONS = {
    (
        "proposition.case-center-deadline-is-two-pm-three-days-for-confirmed-"
        "matter-or-five-days-otherwise-with-registrar-exception"
    ),
    (
        "proposition.case-center-participant-provides-filed-relied-on-and-"
        "compendium-material-subject-to-toronto-and-compendium-exceptions"
    ),
    (
        "proposition.trial-transcript-enters-case-center-only-after-trial-"
        "reference-and-rule-34-18-filing"
    ),
    "proposition.unredacted-sealing-material-uses-trial-coordination-not-case-center",
    (
        "proposition.lawyer-removal-unredacted-material-uses-trial-"
        "coordination-and-redacted-case-center-copy"
    ),
    (
        "proposition.disability-settlement-unredacted-material-uses-trial-"
        "coordination-and-redacted-case-center-copy"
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


def test_central_south_filing_overlay_is_exactly_grounded(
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
        (
            "proposition.central-south-filing-and-case-center-follow-"
            "provincial-requirements"
        ),
        "proposition.central-south-limited-email-filing-uses-local-court-address",
        *CASE_CENTER_PROPOSITIONS,
    } <= _proposition_ids(room)
    assert "provision.rules-4.05.3" in {
        item.provision_id for item in room.provisions
    }
    statements = " ".join(
        item.statement
        for group in (
            room.propositions.governing,
            room.propositions.supporting,
            room.propositions.limiting,
            room.propositions.contrary,
            room.propositions.exception,
            room.propositions.context,
        )
        for item in group
    ).casefold()
    assert "unredacted document" in statements
    assert "is not uploaded to case center" in statements
    assert "only the redacted motion materials are uploaded" in statements
    assert "only the redacted materials are uploaded" in statements

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_central_south_filing_journey_reuses_provincial_and_rule_grounding(
    ontario_registry: Path,
) -> None:
    boundary = "issue.provincial-civil-practice-direction-filing-boundary"
    email = "issue.provincial-email-and-in-person-filing"
    case_center = "issue.case-center-scope-uploads-and-deadlines"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {ISSUE_ID, boundary, email, case_center} <= set(rooms)
    assert {
        (ISSUE_ID, PalaceRelation.AFFECTS, boundary),
        (ISSUE_ID, PalaceRelation.AFFECTS, email),
        (ISSUE_ID, PalaceRelation.AFFECTS, case_center),
    } <= edges

    assert "provision.scj-civil-pd-2" in rooms[boundary].provision_ids
    assert "provision.scj-civil-pd-11" in rooms[email].provision_ids
    assert "provision.rules-4.05" in rooms[email].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
