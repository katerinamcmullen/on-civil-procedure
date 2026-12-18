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
INTERREGIONAL_ID = "issue.central-south-interregional-transfer"
INTRAREGIONAL_ID = "issue.central-south-intraregional-transfer"
MORTGAGE_ID = "issue.central-south-mortgage-commencement"
CLASS_ID = "issue.central-south-class-action-administration"
ROOM_PROVISIONS = {
    INTERREGIONAL_ID: "provision.scj-central-south-pd-190-to-195",
    INTRAREGIONAL_ID: "provision.scj-central-south-pd-196-to-198",
    MORTGAGE_ID: "provision.scj-central-south-pd-199",
    CLASS_ID: "provision.scj-central-south-pd-200-to-201",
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


def test_final_central_south_civil_sections_are_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        rooms = {
            issue_id: explore_issue(registry, issue_id) for issue_id in ROOM_PROVISIONS
        }
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=set(ROOM_PROVISIONS.values()),
        )

    for issue_id, provision_id in ROOM_PROVISIONS.items():
        assert provision_id in {
            item.provision_id for item in rooms[issue_id].provisions
        }
    assert {
        ("proposition.central-south-interregional-motion-files-in-receiving-county"),
        (
            "proposition.central-south-approved-interregional-transfer-uses-"
            "order-then-requisition"
        ),
    } <= _proposition_ids(rooms[INTERREGIONAL_ID])
    assert {
        "proposition.central-south-internal-transfer-motion-stays-at-origin",
        (
            "proposition.central-south-internal-transfer-branches-on-consent-"
            "before-accommodation-check"
        ),
    } <= _proposition_ids(rooms[INTRAREGIONAL_ID])
    assert {
        (
            "proposition.central-south-mortgage-may-start-at-any-designated-"
            "regional-place"
        )
    } <= _proposition_ids(rooms[MORTGAGE_ID])
    assert {
        (
            "proposition.central-south-class-action-uses-provincial-direction-"
            "and-designated-judges"
        ),
        (
            "proposition.central-south-regional-manager-needs-written-class-"
            "action-notice"
        ),
    } <= _proposition_ids(rooms[CLASS_ID])

    assert {item.provision_id for item in authority.provisions} == set(
        ROOM_PROVISIONS.values()
    )


def test_transfer_journey_traverses_both_regional_routes_and_rule_13_1(
    ontario_registry: Path,
) -> None:
    party_transfer = "issue.party-motion-to-transfer-county"
    motion_location = "issue.transfer-motion-location-and-in-person-hearing"
    file_transfer = "issue.transferred-court-file-and-future-filings"
    mode = "issue.provincial-motion-and-application-hearing-modes"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, INTERREGIONAL_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        INTERREGIONAL_ID,
        INTRAREGIONAL_ID,
        party_transfer,
        motion_location,
        file_transfer,
        mode,
    } <= set(rooms)
    assert {
        (
            INTERREGIONAL_ID,
            PalaceRelation.ALTERNATIVE_TO,
            INTRAREGIONAL_ID,
        ),
        (INTERREGIONAL_ID, PalaceRelation.AFFECTS, party_transfer),
        (INTERREGIONAL_ID, PalaceRelation.AFFECTS, motion_location),
        (INTERREGIONAL_ID, PalaceRelation.AFFECTS, file_transfer),
        (INTERREGIONAL_ID, PalaceRelation.AFFECTS, mode),
        (INTRAREGIONAL_ID, PalaceRelation.AFFECTS, party_transfer),
    } <= edges

    assert "provision.rules-13.1.02" in rooms[party_transfer].provision_ids
    assert "provision.rules-13.1.02" in rooms[motion_location].provision_ids
    assert "provision.rules-13.1.02" in rooms[file_transfer].provision_ids
    assert "provision.scj-civil-pd-56-6" in rooms[mode].provision_ids


def test_mortgage_and_class_routes_retrieve_shared_rule_and_provincial_context(
    ontario_registry: Path,
) -> None:
    commencement = "issue.place-of-commencement-and-mortgage-county"
    mortgage_rules = "issue.mortgage-action-scope-and-default-reference"
    class_rules = "issue.class-proceeding-defined-terms-and-title"
    provincial = "issue.provincial-civil-practice-direction-filing-boundary"

    with Registry.open(ontario_registry) as registry:
        mortgage = explore_issue_journey(registry, MORTGAGE_ID, max_depth=1)
        class_action = explore_issue_journey(registry, CLASS_ID, max_depth=1)

    mortgage_rooms = {room.issue.issue_id: room for room in mortgage.rooms}
    class_rooms = {room.issue.issue_id: room for room in class_action.rooms}
    assert {MORTGAGE_ID, commencement, mortgage_rules} <= set(mortgage_rooms)
    assert {CLASS_ID, class_rules, provincial} <= set(class_rooms)
    assert "provision.rules-13.1.01" in mortgage_rooms[commencement].provision_ids
    assert "provision.rules-64.01" in mortgage_rooms[mortgage_rules].provision_ids
    assert "provision.rules-12.01" in class_rooms[class_rules].provision_ids
    assert "provision.scj-civil-pd-scope" in class_rooms[provincial].provision_ids
