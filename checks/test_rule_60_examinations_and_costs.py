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

EXAMINATION_AND_COST_ROOMS = (
    "issue.examination-in-aid-debtor-scope-and-frequency",
    "issue.examination-in-aid-concealment-and-nondebtor-orders",
    "issue.enforcement-costs-entitlement-and-collection",
    "issue.sheriff-costs-and-registrar-fixing",
)


def test_examination_path_reaches_service_contempt_and_downstream_remedies(
    ontario_registry: Path,
) -> None:
    debtor_scope = EXAMINATION_AND_COST_ROOMS[0]
    outcomes = EXAMINATION_AND_COST_ROOMS[1]
    service = "issue.service"
    contempt = "issue.contempt-orders-and-substitute-performance"
    sequestration = "issue.sequestration-leave-scope-and-variation"
    costs_assessment = "issue.costs-assessment-initiation"

    with Registry.open(ontario_registry) as registry:
        overview = explore_issue(registry, debtor_scope)
        journey = explore_issue_journey(
            registry,
            outcomes,
            max_depth=2,
        )
        contempt_overview = explore_issue(registry, contempt)

    assert {
        outcomes,
        contempt,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {sequestration, costs_assessment} <= {
        room.issue_id for room in contempt_overview.adjacent_issues
    }
    assert {outcomes, service} <= {room.issue_id for room in overview.adjacent_issues}
    assert {
        (outcomes, PalaceRelation.AFFECTS, contempt),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    linked_ids = {
        proposition.proposition_id
        for room in journey.rooms
        for proposition in room.propositions.governing
    } | {provision_id for room in journey.rooms for provision_id in room.provision_ids}
    concealed_property = (
        "proposition.examination-indicating-fraudulent-concealment-"
        "permits-debtor-contempt-order"
    )
    assert {
        "provision.rules-60.18",
        "provision.rules-60.11",
        concealed_property,
        "proposition.contempt-finding-opens-six-orders-and-sequestration-leave",
    } <= linked_ids
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_rules_60_18_and_60_19_analysis_preserves_scope_outcomes_and_amounts(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packets = [
            analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rules 60.18 and 60.19 examinations and costs",
                    max_adjacent_rooms=10,
                ),
            )
            for issue_id in EXAMINATION_AND_COST_ROOMS
        ]

    provision_ids = {
        provision.provision_id for packet in packets for provision in packet.provisions
    }
    assert {"provision.rules-60.18", "provision.rules-60.19"} <= provision_ids
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)

    debtor_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    assert "possession, delivery, or sequestration" in debtor_text
    assert "past, present, and future means" in debtor_text
    assert "during a twelve-month period" in debtor_text
    assert "personally or by an alternative to personal service" in debtor_text

    outcome_text = " ".join(
        proposition.statement for proposition in packets[1].propositions.governing
    )
    assert "defeat or defraud creditors" in outcome_text
    assert "may know the listed debtor matters" in outcome_text

    entitlement_text = " ".join(
        proposition.statement for proposition in packets[2].propositions.governing
    )
    assert "partial indemnity scale" in entitlement_text
    assert "$50" in entitlement_text
    assert "supported by receipts" in entitlement_text
    assert "supported by an affidavit" in entitlement_text
    assert "certificate of assessment" in entitlement_text

    fixing_text = " ".join(
        proposition.statement for proposition in packets[3].propositions.governing
    )
    assert "$2,000 exclusive of HST" in fixing_text
    assert "sheriff or registrar" in fixing_text
    assert "$750 plus disbursements" in fixing_text
    assert "must file a bill of costs" in fixing_text
