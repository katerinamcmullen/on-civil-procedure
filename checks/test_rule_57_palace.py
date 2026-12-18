from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)

RULE_57_ROOMS = (
    "issue.costs-discretion-and-factors",
    "issue.costs-materials-and-assessment-directions",
    "issue.motion-and-settlement-costs",
    "issue.forum-and-litigation-guardian-costs",
    "issue.lawyer-personal-costs-liability",
)


def test_rule_57_rooms_traverse_across_costs_and_related_procedure(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        discretion = explore_issue(registry, RULE_57_ROOMS[0])
        motion = explore_issue(registry, RULE_57_ROOMS[2])
        forum = explore_issue(registry, RULE_57_ROOMS[3])
        lawyer = explore_issue(registry, RULE_57_ROOMS[4])

    assert {
        "issue.costs-materials-and-assessment-directions",
        "issue.settlement-and-offers",
        "issue.motions-and-applications",
    } <= {room.issue_id for room in discretion.adjacent_issues}
    assert {
        "issue.motions-and-applications",
        "issue.settlement-and-offers",
    } <= {room.issue_id for room in motion.adjacent_issues}
    assert {
        "issue.jurisdiction-and-forum",
        "issue.parties-and-joinder",
    } <= {room.issue_id for room in forum.adjacent_issues}
    assert "issue.remedies-and-discretionary-relief" in {
        room.issue_id for room in lawyer.adjacent_issues
    }


def test_rule_57_analysis_grounds_every_provision_without_external_authority(
    ontario_registry: Path,
) -> None:
    packets = []
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_57_ROOMS:
            packets.append(
                analyze_ontario_civil_procedure(
                    registry,
                    AnalysisRequest(
                        issue_id=issue_id,
                        query="Rule 57 costs of proceedings",
                        max_adjacent_rooms=10,
                    ),
                )
            )

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } == {f"provision.rules-57.{number:02d}" for number in range(1, 8)}
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)

    factor_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    for required in (
        "written offer to settle or contribute",
        "reasonably expect for the step being fixed",
        "improper, vexatious, unnecessary",
        "refusal to admit",
        "telephone or video conference",
    ):
        assert required in factor_text

    lawyer_orders = next(
        proposition.statement
        for proposition in packets[-1].propositions.governing
        if proposition.proposition_id
        == "proposition.lawyer-causing-or-wasting-costs-may-face-three-orders"
    )
    assert "repayment to the client" in lawyer_orders
    assert "reimbursement" in lawyer_orders
    assert "personally to pay" in lawyer_orders
