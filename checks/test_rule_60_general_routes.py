from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation
from ontario_civil_procedure.registry import RelationDirection

RULE_60_GENERAL_ROOMS = (
    "issue.money-order-enforcement-routes",
    "issue.possession-order-enforcement-routes",
    "issue.non-monetary-order-enforcement",
    "issue.nonparty-order-enforcement",
)


def test_costs_path_traverses_three_hops_from_award_to_enforcement_grounding(
    ontario_registry: Path,
) -> None:
    start = "issue.costs-discretion-and-factors"
    materials = "issue.costs-materials-and-assessment-directions"
    initiation = "issue.costs-assessment-initiation"
    allowances = "issue.costs-assessment-allowances-and-factors"
    certificate = "issue.assessment-certificate-objections-and-appeal"
    enforcement = RULE_60_GENERAL_ROOMS[0]

    with Registry.open(ontario_registry) as registry:
        journey = registry.issue_neighborhood(
            start,
            relations=(PalaceRelation.PREREQUISITE_FOR,),
            direction=RelationDirection.OUTGOING,
            max_depth=3,
            max_issues=10,
            max_linked_records=100,
            max_edges=200,
        )

    assert {issue.issue_id for issue in journey.issues} == {
        start,
        materials,
        initiation,
        allowances,
        certificate,
        enforcement,
    }
    assert {(edge.source_issue_id, edge.target_id) for edge in journey.issue_edges} == {
        (start, initiation),
        (start, materials),
        (materials, initiation),
        (initiation, allowances),
        (initiation, certificate),
        (allowances, certificate),
        (certificate, enforcement),
    }
    linked_ids = {attachment.edge.target_id for attachment in journey.attachments}
    assert {
        "provision.rules-57.01",
        "provision.rules-58.01",
        "provision.rules-58.05",
        "provision.rules-58.09",
        "provision.rules-60.01",
        "provision.rules-60.02",
        "proposition.court-ordinarily-fixes-costs-with-exceptional-assessment-route",
        "proposition.unfixed-rule-or-order-costs-entitlement-triggers-rule-58-assessment",
        "proposition.assessment-certificate-states-costs-assessed-and-allowed",
        "proposition.unpaid-costs-certificate-has-seven-day-enforcement-route",
    } <= linked_ids


def test_journey_continuations_exclude_rooms_already_returned(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(
            registry,
            "issue.assessment-certificate-objections-and-appeal",
            max_depth=4,
        )

    room_ids = {room.issue.issue_id for room in journey.rooms}
    assert "issue.seizure-and-sale-sale-procedure" in room_ids
    assert not room_ids.intersection(journey.continuation_issue_ids)


def test_rules_60_01_to_60_06_analysis_grounds_each_route_and_condition(
    ontario_registry: Path,
) -> None:
    packets = []
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_60_GENERAL_ROOMS:
            packets.append(
                analyze_ontario_civil_procedure(
                    registry,
                    AnalysisRequest(
                        issue_id=issue_id,
                        query="Rules 60.01 to 60.06 enforcement routes",
                        max_adjacent_rooms=10,
                    ),
                )
            )

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } == {f"provision.rules-60.{number:02d}" for number in range(1, 7)}
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)

    money_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    assert "seizure and sale" in money_text
    assert "garnishment" in money_text
    assert "sequestration" in money_text
    assert "appointment of a receiver" in money_text
    assert "within seven days after the certificate is signed" in money_text

    possession_text = " ".join(
        proposition.statement for proposition in packets[1].propositions.governing
    )
    assert "possession of land" in possession_text
    assert "personal property other than money" in possession_text
    assert "not delivered under a writ of delivery" in possession_text

    non_monetary_text = " ".join(
        proposition.statement for proposition in packets[2].propositions.governing
    )
    assert "non-payment act or abstention" in non_monetary_text
    assert "refuses or neglects to obey" in non_monetary_text

    nonparty_text = " ".join(
        proposition.statement for proposition in packets[3].propositions.governing
    )
    assert "order made for that person's benefit" in nonparty_text
    assert "enforced against a person who is not a party" in nonparty_text
