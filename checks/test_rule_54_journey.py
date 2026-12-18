from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue_journey
from ontario_civil_procedure.model import PalaceRelation


def test_rule_54_journey_retrieves_direction_reporting_and_confirmation(
    ontario_registry: Path,
) -> None:
    direction = "issue.directing-a-reference"
    reporting = "issue.motions-and-reports-on-a-reference"
    confirmation = "issue.confirming-and-continuing-a-reference"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, direction, max_depth=3)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {direction, reporting, confirmation} <= set(rooms)
    assert {
        (direction, PalaceRelation.PREREQUISITE_FOR, reporting),
        (reporting, PalaceRelation.PREREQUISITE_FOR, confirmation),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        room_id: set(rooms[room_id].provision_ids)
        for room_id in (direction, reporting, confirmation)
    } == {
        direction: {
            "provision.rules-54.01",
            "provision.rules-54.02",
            "provision.rules-54.03",
            "provision.rules-54.04",
        },
        reporting: {
            "provision.rules-54.05",
            "provision.rules-54.06",
            "provision.rules-54.07",
        },
        confirmation: {
            "provision.rules-54.08",
            "provision.rules-54.09",
            "provision.rules-54.10",
        },
    }
    assert {f"provision.rules-54.{number:02d}" for number in range(1, 11)} <= {
        provision.provision_id for provision in journey.provisions
    }
