from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

RULE_72_ROOMS = {
    "issue.payment-into-court-documents-direction-and-receipt": {
        "72.01",
        "72.02",
    },
    "issue.payment-into-court-notice-receipts-and-legacy-transfer": {"72.02"},
    "issue.payment-out-under-order-report-or-consent": {"72.03"},
    "issue.payment-out-special-recipients-and-disability": {"72.03"},
    "issue.accountant-held-mortgage-discharge": {"72.04"},
    "issue.accountant-funds-stop-order": {"72.05"},
}


def test_rule_72_packets_ground_payment_and_stop_order_routes(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_72_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 72 payment into or out of court",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_72_ROOMS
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
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
        )
    ).casefold()
    assert "written request identifying the rule or statutory authority" in statements
    assert "must not file that notice" in statements
    assert "only under an order" in statements
    assert "neither the payer nor payee is under disability" in statements
    assert "proof satisfactory to the accountant" in statements
    assert "executes the discharge" in statements
    assert "undertake to abide by any later damages order" in statements


def test_rule_72_payment_journey_connects_deposit_to_general_and_special_payout(
    ontario_registry: Path,
) -> None:
    deposit = "issue.payment-into-court-documents-direction-and-receipt"
    notice = "issue.payment-into-court-notice-receipts-and-legacy-transfer"
    payout = "issue.payment-out-under-order-report-or-consent"
    special = "issue.payment-out-special-recipients-and-disability"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, deposit, max_depth=2)

    assert {deposit, notice, payout, special, "issue.reference-payments"} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (deposit, PalaceRelation.PREREQUISITE_FOR, notice),
        (deposit, PalaceRelation.PREREQUISITE_FOR, payout),
        (payout, PalaceRelation.PREREQUISITE_FOR, special),
        (payout, PalaceRelation.AFFECTS, "issue.reference-payments"),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_rule_72_stop_order_routes_to_payment_out(ontario_registry: Path) -> None:
    stop = "issue.accountant-funds-stop-order"
    payout = "issue.payment-out-under-order-report-or-consent"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, stop, max_depth=1)

    assert {stop, payout} <= {room.issue.issue_id for room in journey.rooms}
    assert (stop, PalaceRelation.AFFECTS, payout) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_every_live_rule_72_provision_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_72_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }
        live = {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in registry.rule_group("72").provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert grounded == live
