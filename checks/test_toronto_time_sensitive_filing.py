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

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
ISSUE_ID = "issue.toronto-time-sensitive-filing-and-urgent-judge-request"
PROVISION_IDS = {
    "provision.scj-toronto-pd-6-time-sensitive-filings",
    "provision.scj-toronto-pd-6-time-sensitive-auto-selection",
    "provision.scj-toronto-pd-judge-urgent-hearing-request",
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


def test_toronto_time_sensitive_filing_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = explore_issue(registry, ISSUE_ID)

    assert {item.provision_id for item in result.provisions} == {
        "provision.ontario-civil-online-filing-time-sensitive-exclusion",
        "provision.scj-toronto-pd-civil-scope",
        *PROVISION_IDS,
    }
    assert _proposition_ids(result) == {
        "proposition.toronto-civil-direction-applies-with-provincial-direction",
        "proposition.toronto-time-sensitive-filing-threshold-is-three-or-fewer-business-days",
        "proposition.toronto-time-sensitive-flag-is-automatic-after-court-determination",
        "proposition.toronto-urgent-judge-request-uses-ocpp-flag-and-civil-email",
        "proposition.ontario-guidance-excludes-urgent-and-near-term-toronto-online-submissions",
    }
    assert {item.authority_id for item in result.authorities} == {
        AUTHORITY_ID,
        "authority.ontario-civil-online-filing-guidance",
    }


def test_toronto_time_sensitive_journey_reaches_general_filing_time_and_urgency(
    ontario_registry: Path,
) -> None:
    portal = "issue.ontario-courts-public-portal"
    time = "issue.computation-and-extension-of-time"
    motion_scheduling = "issue.motion-county-and-hearing-date"
    application_scheduling = "issue.application-place-date-and-counterapplication"
    precommencement = "issue.urgent-motion-before-proceeding-commencement"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=3)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {room.issue.issue_id for room in journey.rooms} == {
        ISSUE_ID,
        portal,
        time,
        motion_scheduling,
        application_scheduling,
        precommencement,
    }
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (ISSUE_ID, PalaceRelation.AFFECTS, portal),
        (ISSUE_ID, PalaceRelation.AFFECTS, time),
        (ISSUE_ID, PalaceRelation.AFFECTS, motion_scheduling),
        (ISSUE_ID, PalaceRelation.AFFECTS, application_scheduling),
        (ISSUE_ID, PalaceRelation.AFFECTS, precommencement),
    }
    assert {room.issue.issue_id: set(room.provision_ids) for room in journey.rooms} == {
        ISSUE_ID: {
            "provision.ontario-civil-online-filing-time-sensitive-exclusion",
            "provision.scj-toronto-pd-civil-scope",
            *PROVISION_IDS,
        },
        portal: {
            "provision.ontario-civil-online-filing-toronto-route-and-status",
            "provision.rules-4.05.2.1",
            "provision.scj-civil-pd-scope",
        },
        time: {"provision.rules-3.01", "provision.rules-3.02"},
        motion_scheduling: {"provision.rules-37.03", "provision.rules-37.05"},
        application_scheduling: {"provision.rules-38.03"},
        precommencement: {"provision.rules-37.17"},
    }
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.ontario-civil-online-filing-guidance",
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    }

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.truncated
