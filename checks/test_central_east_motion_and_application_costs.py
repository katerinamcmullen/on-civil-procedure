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
MATERIALS_ISSUE_ID = "issue.central-east-long-motion-confirmation-and-materials"
ISSUE_ID = "issue.central-east-motion-and-application-costs-outlines"
PROVISION_ID = "provision.scj-central-east-pd-100-to-103"
PROPOSITION_ID = "proposition.central-east-missing-costs-outline-may-defeat-costs-award"


def test_central_east_costs_outline_consequence_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={PROVISION_ID},
        )

    assert PROVISION_ID in {item.provision_id for item in room.provisions}
    consequence = next(
        item
        for item in room.propositions.limiting
        if item.proposition_id == PROPOSITION_ID
    )
    assert "must attend" in consequence.statement
    assert "may decline a costs award" in consequence.statement
    direct_ids = {
        item.proposition_id
        for propositions in (
            room.propositions.governing,
            room.propositions.supporting,
            room.propositions.limiting,
            room.propositions.contrary,
            room.propositions.exception,
            room.propositions.context,
        )
        for item in propositions
    }
    assert {
        "proposition.costs-seeker-ordinarily-needs-three-page-outline-for-step",
        "proposition.court-must-use-simplest-expeditious-costs-fixing-process",
    } <= direct_ids
    assert "provision.rules-57.01" in {
        item.provision_id for item in room.provisions
    }
    assert [item.provision_id for item in authority.provisions] == [PROVISION_ID]


def test_central_east_costs_route_reuses_rule_57_and_follows_materials(
    ontario_registry: Path,
) -> None:
    shared_issues = {
        "issue.costs-materials-and-assessment-directions",
        "issue.costs-discretion-and-factors",
    }

    with Registry.open(ontario_registry) as registry:
        costs = explore_issue_journey(registry, ISSUE_ID, max_depth=0)
        materials = explore_issue_journey(registry, MATERIALS_ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in costs.rooms}
    assert {ISSUE_ID, *shared_issues} <= set(rooms)
    assert {
        (ISSUE_ID, PalaceRelation.AFFECTS, shared_issue)
        for shared_issue in shared_issues
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in costs.edges
    }

    rule_57_room = rooms["issue.costs-materials-and-assessment-directions"]
    shared_propositions = {
        item.proposition_id
        for item in (
            rule_57_room.propositions.governing
            + rule_57_room.propositions.limiting
            + rule_57_room.propositions.exception
        )
    }
    assert {
        "proposition.costs-seeker-ordinarily-needs-three-page-outline-for-step",
        "proposition.court-must-use-simplest-expeditious-costs-fixing-process",
    } <= shared_propositions
    assert "provision.rules-57.01" in rule_57_room.provision_ids

    assert (
        MATERIALS_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in materials.edges
    }
