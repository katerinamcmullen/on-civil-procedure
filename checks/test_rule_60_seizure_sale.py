from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation
from ontario_civil_procedure.registry import RelationDirection

SEIZURE_AND_SALE_ROOMS = (
    "issue.seizure-and-sale-issuance",
    "issue.seizure-and-sale-duration-renewal-and-name",
    "issue.seizure-and-sale-creditor-information-and-direction",
    "issue.seizure-and-sale-sheriff-validation",
    "issue.seizure-and-sale-sale-procedure",
    "issue.statutory-documents-directed-to-sheriff",
)


def test_seizure_and_sale_three_hop_path_recovers_the_operational_record(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = registry.issue_neighborhood(
            SEIZURE_AND_SALE_ROOMS[0],
            relations=(PalaceRelation.PREREQUISITE_FOR,),
            direction=RelationDirection.OUTGOING,
            max_depth=3,
            max_issues=10,
            max_linked_records=100,
            max_edges=200,
        )

    assert {issue.issue_id for issue in journey.issues} == set(
        SEIZURE_AND_SALE_ROOMS[:5]
    )
    assert {(edge.source_issue_id, edge.target_id) for edge in journey.issue_edges} == {
        (SEIZURE_AND_SALE_ROOMS[0], SEIZURE_AND_SALE_ROOMS[1]),
        (SEIZURE_AND_SALE_ROOMS[0], SEIZURE_AND_SALE_ROOMS[2]),
        (SEIZURE_AND_SALE_ROOMS[2], SEIZURE_AND_SALE_ROOMS[3]),
        (SEIZURE_AND_SALE_ROOMS[3], SEIZURE_AND_SALE_ROOMS[4]),
    }
    linked_ids = {attachment.edge.target_id for attachment in journey.attachments}
    assert {
        "provision.rules-60.07",
        "proposition.ordinary-seizure-and-sale-issuance-needs-amount-and-entitlement-records",
        "proposition.seizure-and-sale-writ-expires-on-sixth-anniversary",
        "proposition.direction-to-enforce-states-order-payments-interest-costs-and-balance",
        "proposition.improper-or-unsupported-electronic-writ-may-be-withdrawn-during-enforcement",
        "proposition.land-sale-needs-three-thirty-day-notice-measures",
    } <= linked_ids


def test_rules_60_07_and_60_07_1_analysis_preserves_numeric_and_route_forks(
    ontario_registry: Path,
) -> None:
    packets = []
    with Registry.open(ontario_registry) as registry:
        for issue_id in SEIZURE_AND_SALE_ROOMS:
            packets.append(
                analyze_ontario_civil_procedure(
                    registry,
                    AnalysisRequest(
                        issue_id=issue_id,
                        query="Rules 60.07 and 60.07.1 seizure and sale",
                        max_adjacent_rooms=10,
                    ),
                )
            )

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } == {"provision.rules-60.07", "provision.rules-60.07.1"}
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets
    )
    assert all(packet.covered_items and packet.coverage_limits for packet in packets)
    assert all(not packet.forms and not packet.deadline_results for packet in packets)

    issuance_text = " ".join(
        proposition.statement for proposition in packets[0].propositions.governing
    )
    assert "at least six years" in issuance_text
    assert "within one year after the leave order" in issuance_text
    assert "no later than two business days" in issuance_text
    assert "paid into court" in issuance_text
    assert "specified future time" in issuance_text

    renewal_text = " ".join(
        proposition.statement for proposition in packets[1].propositions.governing
    )
    assert "sixth anniversary" in renewal_text
    assert "six-year period preceding the expiry" in renewal_text
    assert "move without notice" in renewal_text

    direction_text = " ".join(
        proposition.statement for proposition in packets[2].propositions.governing
    )
    assert "name, address, telephone number" in direction_text
    assert "assignment document" in direction_text
    assert "enforcement costs" in direction_text

    validation_text = " ".join(
        proposition.statement for proposition in packets[3].propositions.governing
    )
    assert "at any time during enforcement" in validation_text
    assert "court-appointed receiver" in validation_text
    assert "within a reasonable time afterward" in validation_text

    sale_text = " ".join(
        proposition.statement for proposition in packets[4].propositions.governing
    )
    assert "at least ten days before sale" in sale_text
    assert "four months" in sale_text and "six months" in sale_text
    assert "at least thirty days" in sale_text
    assert "The Ontario Gazette" in sale_text
    assert "unsold for want of buyers" in sale_text

    statutory_text = " ".join(
        proposition.statement for proposition in packets[5].propositions.governing
    )
    assert "other than subrule 60.07 (13)" in statutory_text
    assert "amount owing including interest" in statutory_text
