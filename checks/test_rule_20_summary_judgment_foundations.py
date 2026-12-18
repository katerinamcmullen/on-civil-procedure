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

RULE_20_FOUNDATION_ROOMS = {
    "issue.summary-judgment-movants-timing-and-scope": {"20.01"},
    "issue.summary-judgment-evidence-and-responding-burden": {"20.02"},
    "issue.summary-judgment-factums-and-service-times": {"20.03"},
    "issue.summary-judgment-genuine-issue-and-agreed-determination": {"20.04"},
    "issue.summary-judgment-evidence-weighing-credibility-and-mini-trial": {"20.04"},
    "issue.summary-judgment-amount-law-and-accounting-routes": {"20.04"},
}


def test_rule_20_foundation_packets_preserve_motion_and_disposition_branches(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_20_FOUNDATION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="summary judgment under Rules 20.01 to 20.04",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_20_FOUNDATION_ROOMS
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
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "all or part of the pleaded claim" in statements
    assert "special urgency is shown" in statements
    assert "defendant may move" in statements
    assert "information and belief" in statements
    assert "adverse inference" in statements
    assert "may not rest only on pleading allegations or denials" in statements
    assert "specific facts showing a genuine issue" in statements
    assert "factum meeting rule 4.06.1" in statements
    assert "at least seven days" in statements
    assert "at least four days" in statements
    assert "no genuine issue requiring a trial" in statements
    assert "parties agree to summary determination" in statements
    assert "weigh it" in statements
    assert "evaluate a deponent's credibility" in statements
    assert "interests of justice" in statements
    assert "present oral evidence" in statements
    assert "only genuine issue is the amount" in statements
    assert "associate judge hearing the motion must adjourn" in statements
    assert "reference to take the accounts" in statements


def test_rule_20_journey_runs_from_motion_availability_to_disposition(
    ontario_registry: Path,
) -> None:
    availability = "issue.summary-judgment-movants-timing-and-scope"
    evidence = "issue.summary-judgment-evidence-and-responding-burden"
    factums = "issue.summary-judgment-factums-and-service-times"
    disposition = "issue.summary-judgment-genuine-issue-and-agreed-determination"
    factum_content = "issue.factum-argument-citations-and-electronic-format"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(
            registry,
            availability,
            max_depth=3,
        )
        factum_journey = explore_issue_journey(
            registry,
            factums,
            max_depth=1,
        )

    assert {
        availability,
        evidence,
        factums,
        disposition,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {factums, factum_content} <= {
        room.issue.issue_id for room in factum_journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (
        availability,
        PalaceRelation.PREREQUISITE_FOR,
        evidence,
    ) in edges
    assert (evidence, PalaceRelation.PREREQUISITE_FOR, factums) in edges
    assert (factums, PalaceRelation.PREREQUISITE_FOR, disposition) in edges
    factum_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in factum_journey.edges
    }
    assert (factums, PalaceRelation.AFFECTS, factum_content) in factum_edges


def test_rule_20_disposition_journey_exposes_general_and_specialized_powers(
    ontario_registry: Path,
) -> None:
    disposition = "issue.summary-judgment-genuine-issue-and-agreed-determination"
    evidence_powers = (
        "issue.summary-judgment-evidence-weighing-credibility-and-mini-trial"
    )
    specialized = "issue.summary-judgment-amount-law-and-accounting-routes"
    reference = "issue.reference-directions-and-participation"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(
            registry,
            disposition,
            max_depth=1,
        )

    assert {disposition, evidence_powers, specialized, reference} <= {
        room.issue.issue_id for room in journey.rooms
    }
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (
        disposition,
        PalaceRelation.PREREQUISITE_FOR,
        evidence_powers,
    ) in edges
    assert (
        disposition,
        PalaceRelation.PREREQUISITE_FOR,
        specialized,
    ) in edges
    assert (evidence_powers, PalaceRelation.AFFECTS, specialized) in edges
    assert (specialized, PalaceRelation.AFFECTS, reference) in edges


def test_rule_20_foundation_provisions_are_confirmably_grounded(
    ontario_registry: Path,
) -> None:
    expected = {"20.01", "20.02", "20.03", "20.04"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
