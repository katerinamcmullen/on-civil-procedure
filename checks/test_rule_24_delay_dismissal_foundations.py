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

RULE_24_FOUNDATION_CASES = (
    (
        (
            "The plaintiff never served every defendant and did not set the "
            "action down six months after pleadings closed. Can the "
            "non-defaulting defendant seek dismissal for delay?"
        ),
        "issue.action-delay-dismissal-availability-and-mandatory-threshold",
        "24.01",
        ("serve the claim on all defendants", "unless the plaintiff demonstrates"),
    ),
    (
        (
            "Plaintiff is a minor and the defendant moves to dismiss for "
            "delay. Who receives notice and can dismissal occur before the "
            "Children's Lawyer confirms it takes no position?"
        ),
        "issue.delay-dismissal-disability-notice-and-confirmation",
        "24.02",
        ("litigation guardian", "confirms service and takes no position"),
    ),
    (
        (
            "The defendant won a motion dismissing the action for delay and "
            "another defendant had crossclaimed against it. Who must receive "
            "the dismissal order?"
        ),
        "issue.delay-dismissal-order-service-on-crossclaiming-defendants",
        "24.02.1",
        ("every defendant who crossclaimed",),
    ),
)


def test_rule_24_foundations_retrieve_then_ground_each_fact_pattern(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        for query, issue_id, provision_number, fragments in RULE_24_FOUNDATION_CASES:
            packet = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query=query,
                    max_adjacent_rooms=10,
                ),
            )
            propositions = (
                packet.propositions.governing
                + packet.propositions.supporting
                + packet.propositions.limiting
                + packet.propositions.contrary
                + packet.propositions.exception
                + packet.propositions.context
            )
            statements = " ".join(
                proposition.statement for proposition in propositions
            ).casefold()

            assert packet.issue_matches[0].issue.issue_id == issue_id
            assert {
                provision.provision_id.removeprefix("provision.rules-")
                for provision in packet.provisions
            } == {provision_number}
            assert {item.authority_id for item in packet.authorities} == {
                "authority.rules-of-civil-procedure"
            }
            assert all(fragment in statements for fragment in fragments)
            assert packet.covered_items and packet.coverage_limits
            assert not packet.forms and not packet.deadline_results


def test_rule_24_foundation_journey_reaches_safeguards_and_order_service(
    ontario_registry: Path,
) -> None:
    root = "issue.action-delay-dismissal-availability-and-mandatory-threshold"
    disability = "issue.delay-dismissal-disability-notice-and-confirmation"
    order_service = "issue.delay-dismissal-order-service-on-crossclaiming-defendants"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, root, max_depth=2)

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert {
        root,
        disability,
        order_service,
        "issue.litigation-guardian-representation-duties-and-title",
    } <= room_ids
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        (root, PalaceRelation.PREREQUISITE_FOR, disability),
        (root, PalaceRelation.PREREQUISITE_FOR, order_service),
        (disability, PalaceRelation.EXCEPTION_TO, root),
        (
            disability,
            PalaceRelation.AFFECTS,
            "issue.litigation-guardian-representation-duties-and-title",
        ),
    } <= edges
    grounded = {room.issue.issue_id: room.provision_ids for room in journey.rooms}
    assert all(grounded[issue_id] for issue_id in (root, disability, order_service))
    assert {item.authority_id for item in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_rule_24_foundation_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"24.01", "24.02", "24.02.1"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing or result.propositions.limiting
        for result in confirmations.values()
    )
