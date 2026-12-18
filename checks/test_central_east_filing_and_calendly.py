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
FILING_ID = "issue.central-east-electronic-filing-and-civil-compendium"
CALENDLY_ID = "issue.central-east-calendly-civil-scheduling"
FILING_PROVISIONS = {
    "provision.scj-central-east-pd-11-to-14",
    "provision.scj-central-east-pd-20",
}
FILING_PROPOSITIONS = {
    "proposition.central-east-civil-filing-is-electronic-unless-infeasible",
    "proposition.central-east-noncompliant-document-is-not-filed-or-uploaded",
    "proposition.central-east-over-twenty-five-pages-needs-focused-compendium",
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


def test_central_east_filing_and_compendium_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, FILING_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=FILING_PROVISIONS,
        )

    assert {item.provision_id for item in room.provisions} >= FILING_PROVISIONS
    assert _proposition_ids(room) >= FILING_PROPOSITIONS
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

    assert {item.provision_id for item in authority.provisions} == FILING_PROVISIONS


def test_central_east_filing_journey_retrieves_shared_filing_and_case_center_law(
    ontario_registry: Path,
) -> None:
    boundary = "issue.provincial-civil-practice-direction-filing-boundary"
    naming = "issue.provincial-electronic-document-naming"
    alternate_filing = "issue.provincial-email-and-in-person-filing"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    compendium = "issue.case-center-format-compendium-and-file-distinction"
    contexts = {boundary, naming, alternate_filing, case_center, compendium}

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, FILING_ID, max_depth=0)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {FILING_ID, *contexts} <= set(rooms)
    assert {
        (FILING_ID, PalaceRelation.AFFECTS, context) for context in contexts
    } <= edges
    assert _proposition_ids(rooms[FILING_ID]) >= FILING_PROPOSITIONS
    assert "provision.scj-civil-pd-2" in rooms[boundary].provision_ids
    assert rooms[naming].provision_ids
    assert rooms[alternate_filing].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
    assert "provision.rules-4.05.3" in rooms[compendium].provision_ids


def test_central_east_calendly_route_retrieves_event_specific_rooms(
    ontario_registry: Path,
) -> None:
    pretrial = "issue.central-east-consent-pretrial-scheduling"
    triage = "issue.central-east-long-motion-triage-and-readiness"
    proposition_id = (
        "proposition.central-east-calendly-separates-pretrial-and-triage-links"
    )

    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, CALENDLY_ID)
        journey = explore_issue_journey(registry, CALENDLY_ID, max_depth=0)

    assert "provision.scj-central-east-pd-21-to-24-civil" in {
        item.provision_id for item in room.provisions
    }
    assert proposition_id in _proposition_ids(room)
    statement = next(
        item.statement
        for item in room.propositions.governing
        if item.proposition_id == proposition_id
    )
    assert "https://calendly.com/ce-civil-pretrials" in statement
    assert "https://calendly.com/ce-civil" in statement

    rooms = {item.issue.issue_id: item for item in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {CALENDLY_ID, pretrial, triage} <= set(rooms)
    assert {
        (CALENDLY_ID, PalaceRelation.AFFECTS, pretrial),
        (CALENDLY_ID, PalaceRelation.AFFECTS, triage),
    } <= edges
    assert "provision.scj-central-east-pd-111-to-116" in rooms[pretrial].provision_ids
    assert "provision.scj-central-east-pd-60" in rooms[triage].provision_ids
