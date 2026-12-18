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
TRIAGE_ISSUE_ID = "issue.central-east-long-motion-triage-and-readiness"
ISSUE_ID = "issue.central-east-civil-case-conference-request-and-readiness"
PROVISION_IDS = {
    "provision.scj-central-east-pd-104-to-107",
    "provision.scj-central-east-pd-108",
}
PROPOSITION_IDS = {
    "proposition.central-east-civil-conference-request-needs-complete-compliant-submission",
    "proposition.central-east-civil-conference-is-procedural-and-thirty-minutes",
    "proposition.central-east-civil-conference-route-excludes-construction-act-actions",
    "proposition.central-east-running-or-fixed-date-needs-all-motion-materials-filed",
}


def test_central_east_case_conference_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    propositions = (
        room.propositions.governing
        + room.propositions.limiting
        + room.propositions.exception
    )
    assert {item.provision_id for item in room.provisions} >= PROVISION_IDS
    assert {item.proposition_id for item in propositions} >= PROPOSITION_IDS
    assert any(
        "CERcivilappointments@ontario.ca" in item.statement
        for item in room.propositions.governing
    )
    assert any(
        "thirty minutes" in item.statement for item in room.propositions.limiting
    )
    assert any(
        "Construction Act" in item.statement for item in room.propositions.exception
    )
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_case_conference_traverses_rule_50_modes_and_material_readiness(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.rule-50-case-conference-route-agenda-and-powers",
        "issue.provincial-conference-and-scheduling-hearing-modes",
        "issue.motion-material-service-filing-and-deadlines",
        "issue.application-material-service-filing-and-dispensation",
        "issue.central-east-long-motion-confirmation-and-materials",
    }

    with Registry.open(ontario_registry) as registry:
        conference = explore_issue_journey(registry, ISSUE_ID, max_depth=0)
        triage = explore_issue_journey(registry, TRIAGE_ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in conference.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in conference.edges
    }

    shared_rule = rooms["issue.rule-50-case-conference-route-agenda-and-powers"]
    shared_propositions = {
        item.proposition_id
        for item in (
            shared_rule.propositions.governing
            + shared_rule.propositions.limiting
            + shared_rule.propositions.exception
        )
    }
    assert {
        "proposition.judge-may-direct-rule-50-case-conference-at-any-time",
        "proposition.case-conference-addresses-issues-resolution-schedule-and-timetable",
    } <= shared_propositions
    assert "provision.rules-50.13" in shared_rule.provision_ids

    assert (
        TRIAGE_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in triage.edges
    }
