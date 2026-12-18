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
ISSUE_ID = "issue.central-east-post-set-down-leave-rarity"
SHARED_ISSUE_ID = "issue.discovery-after-setting-down"
PROVISION_ID = "provision.scj-central-east-pd-135"
PROPOSITION_ID = "proposition.central-east-post-set-down-leave-is-rare"


def test_central_east_post_set_down_leave_qualification_is_exactly_grounded(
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
    qualification = next(
        item
        for item in room.propositions.limiting
        if item.proposition_id == PROPOSITION_ID
    )
    assert "only in rare circumstances" in qualification.statement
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
        "proposition.party-setting-down-needs-leave-for-further-motion-or-discovery",
        "proposition.discovery-undertakings-survive-setting-down",
        "proposition.other-listed-obligations-survive-setting-down",
        "proposition.request-to-admit-remains-available-after-setting-down",
        "proposition.rule-30.07-duty-survives-setting-down",
        "proposition.specified-post-set-down-motions-do-not-require-leave",
    } <= direct_ids
    assert {
        "provision.rules-48.04-1",
        "provision.rules-48.04-2",
        "provision.rules-48.04-3",
    } <= {item.provision_id for item in room.provisions}
    assert [item.provision_id for item in authority.provisions] == [PROVISION_ID]


def test_central_east_qualification_traverses_complete_rule_48_04_context(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=0)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {ISSUE_ID, SHARED_ISSUE_ID} <= set(rooms)
    assert (
        ISSUE_ID,
        PalaceRelation.AFFECTS,
        SHARED_ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    shared = rooms[SHARED_ISSUE_ID]
    assert {
        "provision.rules-48.04-1",
        "provision.rules-48.04-2",
        "provision.rules-48.04-3",
    } <= set(shared.provision_ids)
    assert {
        "proposition.party-setting-down-needs-leave-for-further-motion-or-discovery",
        "proposition.specified-post-set-down-motions-do-not-require-leave",
    } <= {
        item.proposition_id
        for item in (
            shared.propositions.governing
            + shared.propositions.limiting
            + shared.propositions.exception
        )
    }
