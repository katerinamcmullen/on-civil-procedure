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
CONFIRMATION_ISSUE = "issue.toronto-motion-confirmation-timing"
DATE_SECURITY_ISSUE = "issue.toronto-motion-and-application-date-security"
CONFIRMATION_PROVISIONS = {
    "provision.scj-toronto-pd-judge-motion-confirmation",
    "provision.scj-toronto-pd-associate-judge-motion-confirmation",
}
DATE_SECURITY_PROVISIONS = {
    "provision.scj-toronto-pd-judge-motion-date-security",
    "provision.scj-toronto-pd-associate-judge-motion-date-security",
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


def test_toronto_motion_confirmation_variants_are_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmation = explore_issue(registry, CONFIRMATION_ISSUE)
        date_security = explore_issue(registry, DATE_SECURITY_ISSUE)

    assert {item.provision_id for item in confirmation.provisions} == {
        "provision.scj-toronto-pd-civil-scope",
        *CONFIRMATION_PROVISIONS,
    }
    assert _proposition_ids(confirmation) == {
        "proposition.toronto-civil-direction-applies-with-provincial-direction",
        "proposition.toronto-judge-motion-confirmation-uses-ten-business-day-route",
        "proposition.toronto-judge-abandoned-motion-costs-uses-four-business-day-route",
        "proposition.toronto-associate-judge-motion-confirmation-uses-five-day-route",
        "proposition.toronto-associate-judge-abandoned-motion-costs-uses-four-clear-day-route",
    }
    assert {item.authority_id for item in confirmation.authorities} == {AUTHORITY_ID}

    assert {item.provision_id for item in date_security.provisions} == {
        "provision.scj-toronto-pd-civil-scope",
        *DATE_SECURITY_PROVISIONS,
    }
    assert _proposition_ids(date_security) == {
        "proposition.toronto-civil-direction-applies-with-provincial-direction",
        "proposition.toronto-judge-motion-or-application-date-vacates-after-filing-default",
        "proposition.toronto-associate-judge-short-motion-date-vacates-after-filing-default",
    }
    assert {item.authority_id for item in date_security.authorities} == {AUTHORITY_ID}


def test_toronto_date_security_journey_reaches_confirmation_and_general_rules(
    ontario_registry: Path,
) -> None:
    general_confirmation = "issue.noticed-motion-confirmation-and-consequences"
    time = "issue.computation-and-extension-of-time"
    motion_scheduling = "issue.motion-county-and-hearing-date"
    application_scheduling = "issue.application-place-date-and-counterapplication"
    selected_provisions = CONFIRMATION_PROVISIONS | DATE_SECURITY_PROVISIONS

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(
            registry,
            DATE_SECURITY_ISSUE,
            max_depth=3,
        )
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=selected_provisions,
        )

    expected_rooms = {
        DATE_SECURITY_ISSUE,
        CONFIRMATION_ISSUE,
        general_confirmation,
        time,
        motion_scheduling,
        application_scheduling,
    }
    assert {room.issue.issue_id for room in journey.rooms} == expected_rooms
    assert {
        (
            DATE_SECURITY_ISSUE,
            PalaceRelation.PREREQUISITE_FOR,
            CONFIRMATION_ISSUE,
        ),
        (DATE_SECURITY_ISSUE, PalaceRelation.AFFECTS, motion_scheduling),
        (DATE_SECURITY_ISSUE, PalaceRelation.AFFECTS, application_scheduling),
        (CONFIRMATION_ISSUE, PalaceRelation.AFFECTS, general_confirmation),
        (CONFIRMATION_ISSUE, PalaceRelation.AFFECTS, time),
    } == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    expected_provisions = {
        *selected_provisions,
        "provision.scj-toronto-pd-civil-scope",
        "provision.rules-3.01",
        "provision.rules-3.02",
        "provision.rules-4.02",
        "provision.rules-37.03",
        "provision.rules-37.05",
        "provision.rules-37.10.1",
        "provision.rules-38.03",
    }
    assert {item.provision_id for item in journey.provisions} == expected_provisions
    assert {room.issue.issue_id: set(room.provision_ids) for room in journey.rooms} == {
        DATE_SECURITY_ISSUE: {
            "provision.scj-toronto-pd-civil-scope",
            *DATE_SECURITY_PROVISIONS,
        },
        CONFIRMATION_ISSUE: {
            "provision.scj-toronto-pd-civil-scope",
            *CONFIRMATION_PROVISIONS,
        },
        application_scheduling: {"provision.rules-38.03"},
        motion_scheduling: {"provision.rules-37.03", "provision.rules-37.05"},
        time: {"provision.rules-3.01", "provision.rules-3.02"},
        general_confirmation: {
            "provision.rules-4.02",
            "provision.rules-37.10.1",
        },
    }
    assert {form.form_number for form in journey.forms} == {
        "4A",
        "4B",
        "4C",
        "37B",
    }
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    }

    assert {item.provision_id for item in authority.provisions} == {
        "provision.scj-toronto-pd-judge-motion-confirmation",
        "provision.scj-toronto-pd-judge-motion-date-security",
        "provision.scj-toronto-pd-associate-judge-motion-confirmation",
        "provision.scj-toronto-pd-associate-judge-motion-date-security",
    }
    assert {item.provision_id: item.pinpoint for item in authority.provisions} == {
        "provision.scj-toronto-pd-judge-motion-confirmation": (
            "Part D.2, paragraph 28"
        ),
        "provision.scj-toronto-pd-judge-motion-date-security": (
            "Part D.2, paragraph 34"
        ),
        "provision.scj-toronto-pd-associate-judge-motion-confirmation": (
            "Part D.3, paragraph 41(4)"
        ),
        "provision.scj-toronto-pd-associate-judge-motion-date-security": (
            "Part D.3, paragraph 44"
        ),
    }
    assert authority.truncated
    assert not authority.propositions.contrary
