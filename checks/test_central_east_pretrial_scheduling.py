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
CONSENT_ISSUE_ID = "issue.central-east-consent-pretrial-scheduling"
OPPOSED_ISSUE_ID = "issue.central-east-opposed-pretrial-scheduling"
PROVISION_IDS = {
    "provision.scj-central-east-pd-109-to-110",
    "provision.scj-central-east-pd-111-to-116",
    "provision.scj-central-east-pd-117-to-121",
}


def test_central_east_consent_pretrial_scheduling_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    expected = {
        "proposition.central-east-pretrial-booking-is-party-initiated-without-settlement-certification",
        "proposition.central-east-consent-pretrial-requires-all-party-consent-and-notification",
        "proposition.central-east-unconsented-pretrial-date-is-cancelled",
    }

    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, CONSENT_ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {
        "provision.scj-central-east-pd-109-to-110",
        "provision.scj-central-east-pd-111-to-116",
    } <= {item.provision_id for item in room.provisions}
    assert expected <= {
        item.proposition_id
        for item in (room.propositions.governing + room.propositions.limiting)
    }
    notification = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("all-party-consent-and-notification")
    )
    assert "every counsel and self-represented party consents" in notification.statement
    assert "forward every Calendly email" in notification.statement
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_central_east_opposed_pretrial_scheduling_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    expected = {
        "proposition.central-east-opposed-pretrial-request-has-copied-forty-eight-hour-response-route",
        "proposition.central-east-triage-judge-decides-opposed-pretrial-and-scheduled-attendance",
    }

    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, OPPOSED_ISSUE_ID)

    assert "provision.scj-central-east-pd-117-to-121" in {
        item.provision_id for item in room.provisions
    }
    assert expected <= {item.proposition_id for item in room.propositions.governing}
    assert {
        "proposition.action-pretrial-uses-trial-relative-thirty-to-one-hundred-twenty-day-window",
        "proposition.parties-or-registrar-schedule-action-pretrial-after-set-down",
    } <= {item.proposition_id for item in room.propositions.governing}
    assert "provision.rules-50.02" in {
        item.provision_id for item in room.provisions
    }
    response = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("forty-eight-hour-response-route")
    )
    assert "forty-eight hours" in response.statement
    assert "two typed pages" in response.statement


def test_pretrial_scheduling_routes_traverse_shared_rule_50_context(
    ontario_registry: Path,
) -> None:
    shared_issues = {
        "issue.action-pretrial-conference-scheduling",
        "issue.pretrial-readiness-certificate-and-brief",
        "issue.provincial-conference-and-scheduling-hearing-modes",
        "issue.computation-and-extension-of-time",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CONSENT_ISSUE_ID, max_depth=1)
        reverse_journey = explore_issue_journey(
            registry,
            OPPOSED_ISSUE_ID,
            max_depth=1,
        )

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {CONSENT_ISSUE_ID, OPPOSED_ISSUE_ID, *shared_issues} <= set(rooms)
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (
        CONSENT_ISSUE_ID,
        PalaceRelation.ALTERNATIVE_TO,
        OPPOSED_ISSUE_ID,
    ) in edges
    assert CONSENT_ISSUE_ID in {room.issue.issue_id for room in reverse_journey.rooms}
    assert (
        CONSENT_ISSUE_ID,
        PalaceRelation.ALTERNATIVE_TO,
        OPPOSED_ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in reverse_journey.edges
    }
    assert (
        CONSENT_ISSUE_ID,
        PalaceRelation.AFFECTS,
        "issue.pretrial-readiness-certificate-and-brief",
    ) in edges
    assert (
        OPPOSED_ISSUE_ID,
        PalaceRelation.AFFECTS,
        "issue.action-pretrial-conference-scheduling",
    ) in edges

    scheduling = rooms["issue.action-pretrial-conference-scheduling"]
    assert "provision.rules-50.02" in scheduling.provision_ids
    assert {
        "proposition.parties-or-registrar-schedule-action-pretrial-after-set-down",
        "proposition.action-pretrial-uses-trial-relative-thirty-to-one-hundred-twenty-day-window",
    } <= {item.proposition_id for item in scheduling.propositions.governing}
    assert (
        "provision.rules-50.03.1"
        in rooms["issue.pretrial-readiness-certificate-and-brief"].provision_ids
    )
