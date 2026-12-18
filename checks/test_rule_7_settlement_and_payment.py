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

RULE_7_SETTLEMENT_ROOMS = {
    "issue.settlement-approval-for-party-under-disability": {"7.08"},
    "issue.disability-settlement-approval-materials-and-confidentiality": {"7.08"},
    "issue.disability-settlement-written-hearing-and-public-office-report": {"7.08"},
    "issue.money-payable-to-person-under-disability": {"7.09"},
}


def test_rule_7_settlement_packets_preserve_approval_and_payment_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_7_SETTLEMENT_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="settlement or payment involving a person under disability",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_7_SETTLEMENT_ROOMS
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

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing + packet.propositions.exception
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "not binding on that person without a judge's approval" in statements
    assert "judgment also may not be obtained on consent" in statements
    assert "before a proceeding is commenced" in statements
    assert "without notice to another party" in statements
    assert "written consent from a minor over sixteen" in statements
    assert "solicitor-client privileged information" in statements
    assert "do not form part of the court file" in statements
    assert "heard in writing without attendance" in statements
    assert "written report stating objections" in statements
    assert "not a minor must be paid into court" in statements
    assert "having regard to the provisions" in statements
    assert "paid to the children's lawyer" in statements


def test_rule_7_settlement_journey_reaches_materials_hearing_and_payment(
    ontario_registry: Path,
) -> None:
    approval = "issue.settlement-approval-for-party-under-disability"
    materials = "issue.disability-settlement-approval-materials-and-confidentiality"
    hearing = "issue.disability-settlement-written-hearing-and-public-office-report"
    payment = "issue.money-payable-to-person-under-disability"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, approval, max_depth=3)

    assert {approval, materials, hearing, payment} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (approval, PalaceRelation.PREREQUISITE_FOR, materials) in edges
    assert (materials, PalaceRelation.PREREQUISITE_FOR, hearing) in edges
    assert (hearing, PalaceRelation.PREREQUISITE_FOR, payment) in edges


def test_rule_7_settlement_and_payment_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmations = {
            number: confirm_rule(registry, number) for number in ("7.08", "7.09")
        }

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
