from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_3_ROOMS = {
    "issue.computation-and-extension-of-time": {"3.01", "3.02"},
    "issue.hearing-calendar-and-absent-opposite-party": {"3.03"},
    "issue.timetable-amendment-and-noncompliance": {"3.04"},
}


def test_rule_3_packets_ground_time_behavior_without_automatic_calculation(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_3_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 3 time",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_3_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing + packet.propositions.limiting
        )
    ).casefold()
    assert "exclude the first-event day" in statements
    assert "seven days or less exclude holidays" in statements
    assert "after 4 p.m." in statements
    assert "before or after the prescribed time expires" in statements
    assert "only an appellate-court judge" in statements
    assert "december 24 through the following january 6" in statements
    assert "15 minutes after its fixed time" in statements
    assert "unless the order expressly prohibits" in statements
    assert "cannot change the date" in statements
    assert "strike that party's defence" in statements


def test_rule_3_time_journey_exposes_affected_procedural_rooms(
    ontario_registry: Path,
) -> None:
    time = "issue.computation-and-extension-of-time"
    service = "issue.service"
    appeals = "issue.appeals-and-review"
    defence = "issue.statement-of-defence-after-service"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, time, max_depth=1)

    assert {time, service, appeals, defence} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (time, PalaceRelation.AFFECTS, service),
        (time, PalaceRelation.AFFECTS, appeals),
        (time, PalaceRelation.AFFECTS, defence),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_every_live_rule_3_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("3")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(group.provisions) == 4
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing or result.propositions.limiting
        for result in confirmations.values()
    )
