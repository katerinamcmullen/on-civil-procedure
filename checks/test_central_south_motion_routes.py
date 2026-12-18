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
CLASSIFICATION_ID = "issue.central-south-short-and-long-motion-classification"
DOCUMENT_ID = "issue.central-south-motion-document-navigation"
SHORT_ID = "issue.central-south-short-motion-preparation"
READY_ID = "issue.central-south-long-motion-ready-list"
MATERIALS_ID = "issue.central-south-long-motion-materials-and-timetable"
ROOM_PROVISIONS = {
    DOCUMENT_ID: "provision.scj-central-south-pd-128",
    SHORT_ID: "provision.scj-central-south-pd-130-to-134",
    READY_ID: "provision.scj-central-south-pd-137-to-139",
    MATERIALS_ID: "provision.scj-central-south-pd-140-to-143",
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


def test_central_south_motion_stages_are_individually_grounded(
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
        "proposition.central-south-motion-documents-require-durable-navigation",
        (
            "proposition.central-south-document-noncompliance-has-"
            "discretionary-consequences"
        ),
    } <= _proposition_ids(rooms[DOCUMENT_ID])
    assert {
        "proposition.central-south-short-motion-day-depends-on-courthouse",
        ("proposition.central-south-short-motion-affidavits-and-exhibits-are-limited"),
        (
            "proposition.central-south-short-motion-needs-separate-order-"
            "confirmation-and-upload"
        ),
    } <= _proposition_ids(rooms[SHORT_ID])
    assert {
        (
            "proposition.central-south-long-matter-enters-ready-list-after-"
            "materials-filed"
        ),
        (
            "proposition.central-south-long-matter-needs-initial-and-thursday-"
            "confirmations"
        ),
    } <= _proposition_ids(rooms[READY_ID])
    assert {
        ("proposition.central-south-long-matter-timetable-breach-uses-earlier-motion"),
        (
            "proposition.central-south-long-matter-needs-factum-essential-"
            "compendium-and-upload"
        ),
    } <= _proposition_ids(rooms[MATERIALS_ID])
    materials_text = " ".join(
        item.statement
        for items in (
            rooms[MATERIALS_ID].propositions.governing,
            rooms[MATERIALS_ID].propositions.supporting,
            rooms[MATERIALS_ID].propositions.limiting,
            rooms[MATERIALS_ID].propositions.contrary,
            rooms[MATERIALS_ID].propositions.exception,
            rooms[MATERIALS_ID].propositions.context,
        )
        for item in items
    ).casefold()
    assert "at least 12-point font" in materials_text
    assert "applicable timelines may cause an adjournment or costs" in materials_text
    assert "each party files and uploads a compendium" in materials_text
    assert "joint compendium may be filed with the respondent's factum" in materials_text

    assert {item.provision_id for item in authority.provisions} == set(
        ROOM_PROVISIONS.values()
    )


def test_motion_classification_traverses_short_and_long_regional_branches(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, CLASSIFICATION_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {CLASSIFICATION_ID, SHORT_ID, READY_ID, MATERIALS_ID} <= set(rooms)
    assert {
        (CLASSIFICATION_ID, PalaceRelation.PREREQUISITE_FOR, SHORT_ID),
        (CLASSIFICATION_ID, PalaceRelation.PREREQUISITE_FOR, READY_ID),
        (CLASSIFICATION_ID, PalaceRelation.PREREQUISITE_FOR, MATERIALS_ID),
    } <= edges
    assert ROOM_PROVISIONS[SHORT_ID] in rooms[SHORT_ID].provision_ids
    assert ROOM_PROVISIONS[READY_ID] in rooms[READY_ID].provision_ids
    assert ROOM_PROVISIONS[MATERIALS_ID] in rooms[MATERIALS_ID].provision_ids


def test_long_motion_stages_retrieve_their_own_shared_legal_context(
    ontario_registry: Path,
) -> None:
    confirmation = "issue.central-south-civil-confirmation"
    time = "issue.computation-and-extension-of-time"
    factum = "issue.provincial-motion-factum-requirement-and-page-cap"
    compendium = "issue.case-center-format-compendium-and-file-distinction"
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    costs = "issue.costs-discretion-and-factors"

    with Registry.open(ontario_registry) as registry:
        ready_journey = explore_issue_journey(registry, READY_ID, max_depth=0)
        materials_journey = explore_issue_journey(registry, MATERIALS_ID, max_depth=0)

    ready_rooms = {room.issue.issue_id: room for room in ready_journey.rooms}
    ready_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in ready_journey.edges
    }
    materials_rooms = {
        room.issue.issue_id: room for room in materials_journey.rooms
    }
    materials_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in materials_journey.edges
    }
    assert {READY_ID, confirmation, time} <= set(ready_rooms)
    assert {
        MATERIALS_ID,
        DOCUMENT_ID,
        time,
        factum,
        compendium,
        case_center,
        costs,
    } <= set(materials_rooms)
    assert {
        (READY_ID, PalaceRelation.AFFECTS, confirmation),
        (READY_ID, PalaceRelation.AFFECTS, time),
    } <= ready_edges
    assert {
        (MATERIALS_ID, PalaceRelation.AFFECTS, DOCUMENT_ID),
        (MATERIALS_ID, PalaceRelation.AFFECTS, factum),
        (MATERIALS_ID, PalaceRelation.AFFECTS, compendium),
        (MATERIALS_ID, PalaceRelation.AFFECTS, case_center),
        (MATERIALS_ID, PalaceRelation.AFFECTS, costs),
    } <= materials_edges

    assert ROOM_PROVISIONS[READY_ID] in ready_rooms[READY_ID].provision_ids
    assert ROOM_PROVISIONS[MATERIALS_ID] in materials_rooms[MATERIALS_ID].provision_ids
    assert "provision.scj-civil-pd-41" in materials_rooms[factum].provision_ids
    assert "provision.rules-4.05.3" in materials_rooms[compendium].provision_ids
    assert "provision.rules-4.05.3" in materials_rooms[case_center].provision_ids
    assert "provision.rules-57.01" in materials_rooms[costs].provision_ids
    assert "provision.rules-3.01" in ready_rooms[time].provision_ids
