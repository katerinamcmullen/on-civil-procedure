from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_2_2_ROOMS = {
    "issue.vexatious-litigant-order-terms-and-initiation": {
        "2.2.01",
        "2.2.02",
    },
    "issue.person-sought-vexatious-litigant-order": {"2.2.03"},
    "issue.judge-initiated-vexatious-litigant-review": {"2.2.04"},
    "issue.vexatious-litigant-response-and-reply": {"2.2.05"},
    "issue.vexatious-litigant-initial-review": {"2.2.06"},
    "issue.vexatious-litigant-hearing-and-disposition": {"2.2.07"},
    "issue.leave-despite-vexatious-litigant-order": {"2.2.08"},
    "issue.proceeding-without-vexatious-litigant-leave": {"2.2.09"},
}


def test_rule_2_2_packets_ground_rules_behavior_without_external_authority(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_2_2_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 2.2 vexatious litigant procedure",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_2_2_ROOMS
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
    assert "person's motion or application" in statements
    assert "best-efforts knowledge" in statements
    assert "cannot be dispensed with" in statements
    assert "cannot be set aside or varied" in statements
    assert "within 20 days after receiving" in statements
    assert "within 30 days" in statements
    assert "directing a hearing" in statements
    assert "cannot be set aside or varied" in statements
    assert "statutory appeal or review right" in statements
    assert "using the manner provided by subrule 38.01 (3)" in statements
    assert "must stay or dismiss" in statements
    assert "refuse to issue originating process" in statements


def test_rule_2_2_journeys_connect_both_entries_to_review_and_enforcement(
    ontario_registry: Path,
) -> None:
    terms = "issue.vexatious-litigant-order-terms-and-initiation"
    person = "issue.person-sought-vexatious-litigant-order"
    judge = "issue.judge-initiated-vexatious-litigant-review"
    response = "issue.vexatious-litigant-response-and-reply"
    review = "issue.vexatious-litigant-initial-review"
    hearing = "issue.vexatious-litigant-hearing-and-disposition"
    leave = "issue.leave-despite-vexatious-litigant-order"
    enforcement = "issue.proceeding-without-vexatious-litigant-leave"

    with Registry.open(ontario_registry) as registry:
        entries = explore_issue(registry, terms)
        person_path = explore_issue_journey(registry, person, max_depth=3)
        judge_path = explore_issue_journey(registry, judge, max_depth=3)
        post_order = explore_issue_journey(registry, hearing, max_depth=2)

    assert {person, judge} <= {room.issue_id for room in entries.adjacent_issues}
    assert {person, response, review, hearing} <= {
        room.issue.issue_id for room in person_path.rooms
    }
    assert {judge, response, review, hearing} <= {
        room.issue.issue_id for room in judge_path.rooms
    }
    assert {hearing, leave, enforcement} <= {
        room.issue.issue_id for room in post_order.rooms
    }
    assert {
        (person, PalaceRelation.PREREQUISITE_FOR, response),
        (judge, PalaceRelation.PREREQUISITE_FOR, response),
        (response, PalaceRelation.PREREQUISITE_FOR, review),
        (review, PalaceRelation.PREREQUISITE_FOR, hearing),
        (hearing, PalaceRelation.PREREQUISITE_FOR, leave),
        (leave, PalaceRelation.AFFECTS, enforcement),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for journey in (person_path, judge_path, post_order)
        for edge in journey.edges
    }


def test_every_live_rule_2_2_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("2.2")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(group.provisions) == 9
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing or result.propositions.limiting
        for result in confirmations.values()
    )
