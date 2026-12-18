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
ISSUE_ID = "issue.central-east-mortgage-commencement-and-transfer-routing"
PROVISION_IDS = {
    "provision.scj-central-east-pd-25",
    "provision.scj-central-east-pd-26-to-28",
}
PROPOSITION_ID = (
    "proposition.central-east-mortgage-proceeding-may-start-in-barrie-or-oshawa"
)
TRANSFER_PROPOSITION_ID = (
    "proposition.central-east-interregional-transfer-uses-destination-region"
)


def test_central_east_mortgage_designation_and_transfer_overlay_are_grounded(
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
    designation = next(
        item
        for item in room.propositions.governing
        if item.proposition_id == PROPOSITION_ID
    )
    assert "Barrie or Oshawa" in designation.statement
    assert "property anywhere in the Central East Region" in designation.statement
    transfer = next(
        item
        for item in room.propositions.governing
        if item.proposition_id == TRANSFER_PROPOSITION_ID
    )
    assert "proposed destination region" in transfer.statement
    assert "own initiative at a motion or other hearing" in transfer.statement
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
        "proposition.party-may-seek-county-transfer-for-likely-unfair-hearing-or-interest-of-justice",
        "proposition.interest-of-justice-transfer-assesses-nine-location-convenience-and-process-factors",
        "proposition.transfer-motion-may-be-brought-and-if-in-person-heard-in-destination-county",
        "proposition.court-initiated-transfer-requires-eligible-judicial-officer-case-conference-and-justice-factors",
        "proposition.county-transfer-order-moves-court-file-and-all-future-required-filings",
    } <= direct_ids
    assert "provision.rules-13.1.02" in {
        item.provision_id for item in room.provisions
    }
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_central_east_route_reuses_complete_rule_13_1_transfer_rooms(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.place-of-commencement-and-mortgage-county",
        "issue.party-motion-to-transfer-county",
        "issue.transfer-motion-location-and-in-person-hearing",
        "issue.court-initiated-county-transfer-and-case-conference",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=0)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    commencement = rooms["issue.place-of-commencement-and-mortgage-county"]
    assert "provision.rules-13.1.01" in commencement.provision_ids
    assert (
        "proposition.mortgage-related-originating-process-starts-in-regionally-designated-county"
        in {item.proposition_id for item in commencement.propositions.governing}
    )
    transfer = rooms["issue.party-motion-to-transfer-county"]
    assert "provision.rules-13.1.02" in transfer.provision_ids
    hearing = rooms["issue.transfer-motion-location-and-in-person-hearing"]
    assert (
        "proposition.transfer-motion-may-be-brought-and-if-in-person-heard-in-destination-county"
        in {item.proposition_id for item in hearing.propositions.governing}
    )
