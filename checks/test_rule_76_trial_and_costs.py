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

RULE_76_TRIAL_ROOMS = {
    "issue.simplified-procedure-trial-readiness": {"76.09"},
    "issue.simplified-procedure-expert-affidavits": {"76.09.1"},
    "issue.simplified-procedure-trial-management-plan": {"76.10"},
    "issue.simplified-pretrial-materials-and-trial-planning": {"76.10"},
    "issue.simplified-procedure-trial-record": {"76.11"},
    "issue.simplified-procedure-summary-trial-and-judgment": {"76.12"},
    "issue.simplified-procedure-cost-and-disbursement-caps": {"76.12.1"},
    "issue.simplified-procedure-low-award-cost-consequences": {"76.13"},
    "issue.simplified-procedure-route-change-and-valuation-costs": {"76.13"},
    "issue.simplified-procedure-jury-transition": {"76.14"},
}


def test_rule_76_trial_packets_ground_behavior_without_forms_or_calculations(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_76_TRIAL_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 76 trial and costs",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_76_TRIAL_ROOMS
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
            + packet.propositions.context
        )
    ).casefold()
    assert "within 180 days" in statements
    assert "settlement discussion" in statements
    assert "must comply with rule 53.03" in statements
    assert "at least 30 days" in statements
    assert "at least five days" in statements
    assert "at least 10 days" in statements
    assert "plaintiff's affidavit" in statements
    assert "may not exceed five days" in statements
    assert "$50,000 in costs" in statements
    assert "$25,000 in disbursements" in statements
    assert "recovers no costs" in statements
    assert "substantial indemnity basis" in statements
    assert "substitute $50,000" in statements
    assert "substitute $100,000" in statements
    assert "jury notice was delivered before" in statements


def test_rule_76_journeys_connect_readiness_trial_and_cost_consequences(
    ontario_registry: Path,
) -> None:
    settlement = "issue.simplified-procedure-settlement-and-disclosure-meeting"
    readiness = "issue.simplified-procedure-trial-readiness"
    experts = "issue.simplified-procedure-expert-affidavits"
    plan = "issue.simplified-procedure-trial-management-plan"
    materials = "issue.simplified-pretrial-materials-and-trial-planning"
    record = "issue.simplified-procedure-trial-record"
    trial = "issue.simplified-procedure-summary-trial-and-judgment"
    caps = "issue.simplified-procedure-cost-and-disbursement-caps"
    low_award = "issue.simplified-procedure-low-award-cost-consequences"
    route_costs = "issue.simplified-procedure-route-change-and-valuation-costs"

    with Registry.open(ontario_registry) as registry:
        setup = explore_issue_journey(registry, settlement, max_depth=3)
        finish = explore_issue_journey(registry, materials, max_depth=3)
        costs = explore_issue_journey(registry, caps, max_depth=1)

    assert {settlement, readiness, experts, plan, materials} <= {
        room.issue.issue_id for room in setup.rooms
    }
    assert {materials, record, trial, caps, low_award} <= {
        room.issue.issue_id for room in finish.rooms
    }
    assert {
        (settlement, PalaceRelation.PREREQUISITE_FOR, readiness),
        (readiness, PalaceRelation.PREREQUISITE_FOR, experts),
        (readiness, PalaceRelation.PREREQUISITE_FOR, plan),
        (experts, PalaceRelation.PREREQUISITE_FOR, materials),
        (plan, PalaceRelation.PREREQUISITE_FOR, materials),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in setup.edges
    }
    assert {
        (materials, PalaceRelation.PREREQUISITE_FOR, record),
        (record, PalaceRelation.PREREQUISITE_FOR, trial),
        (trial, PalaceRelation.PREREQUISITE_FOR, caps),
        (trial, PalaceRelation.PREREQUISITE_FOR, low_award),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in finish.edges
    }
    assert {caps, route_costs, low_award} <= {
        room.issue.issue_id for room in costs.rooms
    }


def test_every_live_rule_76_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("76")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    revoked = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None and provision.catalog.status.value == "revoked"
    }
    grounded = {
        number
        for number, result in confirmations.items()
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.exception
            or result.propositions.context
        )
    }

    assert len(live) == 15
    assert revoked == {"76.06", "76.07"}
    assert grounded == live
