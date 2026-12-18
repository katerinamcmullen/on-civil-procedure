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
BRIEF_ID = "issue.central-south-pretrial-brief"
READINESS_ID = "issue.central-south-pretrial-report-and-readiness"
PROVISION_IDS = {
    "provision.scj-central-south-pd-158",
    "provision.scj-central-south-pd-159-to-164",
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


def test_central_south_pretrial_stages_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        brief = explore_issue(registry, BRIEF_ID)
        readiness = explore_issue(registry, READINESS_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert "provision.scj-central-south-pd-158" in {
        item.provision_id for item in brief.provisions
    }
    assert "provision.scj-central-south-pd-159-to-164" in {
        item.provision_id for item in readiness.provisions
    }
    assert {
        ("proposition.central-south-pretrial-brief-uses-excerpts-and-executive-summary")
    } <= _proposition_ids(brief)
    assert {
        (
            "proposition.central-south-pretrial-report-needs-consultation-and-"
            "five-day-filing"
        ),
        "proposition.central-south-pretrial-agreement-does-not-bind-judge",
        (
            "proposition.central-south-pretrial-has-trial-proximity-and-"
            "expert-readiness-rules"
        ),
    } <= _proposition_ids(readiness)

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_pretrial_rooms_link_parallel_duties_and_retrieve_shared_rules(
    ontario_registry: Path,
) -> None:
    regular_report = "issue.pretrial-report-certification-and-lawyer-undertaking"
    simplified_report = "issue.simplified-pretrial-materials-and-trial-planning"
    scheduling = "issue.action-pretrial-conference-scheduling"
    certificate = "issue.pretrial-readiness-certificate-and-brief"
    experts = "issue.expert-reports-and-testimony"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    time = "issue.computation-and-extension-of-time"
    costs = "issue.costs-discretion-and-factors"

    with Registry.open(ontario_registry) as registry:
        brief_journey = explore_issue_journey(registry, BRIEF_ID, max_depth=0)
        readiness_journey = explore_issue_journey(registry, READINESS_ID, max_depth=0)

    brief_rooms = {room.issue.issue_id: room for room in brief_journey.rooms}
    brief_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in brief_journey.edges
    }
    rooms = {room.issue.issue_id: room for room in readiness_journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in readiness_journey.edges
    }
    assert {BRIEF_ID, READINESS_ID} <= set(brief_rooms)
    assert (BRIEF_ID, PalaceRelation.AFFECTS, READINESS_ID) in brief_edges
    assert {
        READINESS_ID,
        regular_report,
        simplified_report,
        scheduling,
        certificate,
        experts,
        case_center,
        time,
        costs,
    } <= set(rooms)
    assert {
        (READINESS_ID, PalaceRelation.AFFECTS, regular_report),
        (READINESS_ID, PalaceRelation.AFFECTS, simplified_report),
        (READINESS_ID, PalaceRelation.AFFECTS, scheduling),
        (READINESS_ID, PalaceRelation.AFFECTS, certificate),
        (READINESS_ID, PalaceRelation.AFFECTS, experts),
        (READINESS_ID, PalaceRelation.AFFECTS, case_center),
        (READINESS_ID, PalaceRelation.AFFECTS, time),
        (READINESS_ID, PalaceRelation.AFFECTS, costs),
    } <= edges

    assert "provision.rules-50.08" in rooms[regular_report].provision_ids
    assert "provision.rules-76.10" in rooms[simplified_report].provision_ids
    assert "provision.rules-50.02" in rooms[scheduling].provision_ids
    assert "provision.rules-50.03.1" in rooms[certificate].provision_ids
    assert "provision.rules-53.03" in rooms[experts].provision_ids
    assert "provision.rules-4.05.3" in rooms[case_center].provision_ids
    assert "provision.rules-3.01" in rooms[time].provision_ids
    assert "provision.rules-57.01" in rooms[costs].provision_ids
