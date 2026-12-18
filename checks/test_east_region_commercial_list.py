from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    IssueExplorationResult,
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-east-region-practice-direction"
ISSUE_ID = "issue.east-region-commercial-list-eligibility-and-urgent-routing"
PROVISION_IDS = {
    "provision.scj-east-pd-scope",
    "provision.scj-east-pd-45-commercial-list-purpose",
    "provision.scj-east-pd-46-commercial-list-filing",
    "provision.scj-east-pd-48-commercial-list-eligibility",
    "provision.scj-east-pd-49-to-51-commercial-list-filing-location",
    "provision.scj-east-pd-52-commercial-list-title",
    "provision.scj-east-pd-53-to-54-commercial-list-appointment",
}


def _proposition_ids(result: IssueExplorationResult) -> set[str]:
    groups = result.propositions
    return {
        proposition.proposition_id
        for role in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in role
    }


def test_east_region_commercial_list_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = explore_issue(registry, ISSUE_ID)

    assert {item.provision_id for item in result.provisions} == PROVISION_IDS
    assert _proposition_ids(result) == {
        "proposition.east-region-direction-applies-with-provincial-direction",
        "proposition.east-commercial-list-addresses-time-sensitive-and-urgent-commercial-matters",
        "proposition.east-commercial-list-uses-normal-civil-filing-outside-bankruptcy",
        "proposition.east-commercial-list-eligibility-remains-team-lead-discretionary",
        "proposition.east-commercial-list-eligibility-covers-six-commercial-routes",
        "proposition.east-commercial-list-filing-location-depends-on-intended-or-existing-proceeding",
        "proposition.east-commercial-list-title-preserves-file-number-and-location",
        "proposition.east-commercial-list-appointment-uses-coordinator-and-tuesday-practice-court",
        "proposition.east-commercial-list-more-urgent-matter-goes-for-judicial-directions",
    }
    assert {item.authority_id for item in result.authorities} == {AUTHORITY_ID}


def test_east_commercial_list_journey_reaches_existing_procedural_rule_rooms(
    ontario_registry: Path,
) -> None:
    motion_scheduling = "issue.motion-county-and-hearing-date"
    application_scheduling = "issue.application-place-date-and-counterapplication"
    commencement = "issue.place-of-commencement-and-mortgage-county"
    filing = "issue.document-issuance-filing-channels-and-place"
    urgent = "issue.urgent-motion-before-proceeding-commencement"
    injunction = "issue.interlocutory-injunction-or-mandatory-order-motion-route"
    receiver = "issue.receiver-definition-and-appointment-route"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=3)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    contexts = {
        motion_scheduling,
        application_scheduling,
        commencement,
        filing,
        urgent,
        injunction,
        receiver,
    }
    assert {room.issue.issue_id for room in journey.rooms} == {ISSUE_ID, *contexts}
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts}
    assert {room.issue.issue_id: set(room.provision_ids) for room in journey.rooms} == {
        ISSUE_ID: PROVISION_IDS,
        motion_scheduling: {"provision.rules-37.03", "provision.rules-37.05"},
        application_scheduling: {"provision.rules-38.03"},
        commencement: {"provision.rules-13.1.01"},
        filing: {
            "provision.rules-4.05",
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-11",
        },
        urgent: {"provision.rules-37.17"},
        injunction: {"provision.rules-40.01"},
        receiver: {"provision.rules-41.01", "provision.rules-41.02"},
    }
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    }

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
