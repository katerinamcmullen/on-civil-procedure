from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation
from ontario_civil_procedure.registry import RelationDirection

GARNISHMENT_ROOMS = (
    "issue.garnishment-issuance-and-renewal",
    "issue.garnishment-service-liability-and-statement",
    "issue.garnishment-hearing-default-and-termination",
    "issue.garnishment-joint-debt-and-co-owner",
)


def test_garnishment_path_branches_from_service_into_hearing_and_co_owner_routes(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = registry.issue_neighborhood(
            GARNISHMENT_ROOMS[0],
            relations=(PalaceRelation.PREREQUISITE_FOR,),
            direction=RelationDirection.OUTGOING,
            max_depth=3,
            max_issues=10,
            max_linked_records=100,
            max_edges=200,
        )

    assert {issue.issue_id for issue in journey.issues} == set(GARNISHMENT_ROOMS)
    assert {(edge.source_issue_id, edge.target_id) for edge in journey.issue_edges} == {
        (GARNISHMENT_ROOMS[0], GARNISHMENT_ROOMS[1]),
        (GARNISHMENT_ROOMS[1], GARNISHMENT_ROOMS[2]),
        (GARNISHMENT_ROOMS[1], GARNISHMENT_ROOMS[3]),
    }
    linked_ids = {attachment.edge.target_id for attachment in journey.attachments}
    assert {
        "provision.rules-60.08",
        "proposition.garnishment-filing-needs-entered-order-entitlement-and-financial-details",
        "proposition.garnishee-liability-is-capped-less-ten-dollars-and-due-on-later-date",
        "proposition.garnishment-hearing-has-listed-participants-powers-and-judge-referral",
        "proposition.co-owner-has-thirty-days-to-preserve-stated-garnishment-disputes",
    } <= linked_ids


def test_rule_60_08_analysis_preserves_garnishment_conditions_and_forks(
    ontario_registry: Path,
) -> None:
    packets = []
    with Registry.open(ontario_registry) as registry:
        for issue_id in GARNISHMENT_ROOMS:
            packets.append(
                analyze_ontario_civil_procedure(
                    registry,
                    AnalysisRequest(
                        issue_id=issue_id,
                        query="Rule 60.08 garnishment",
                        max_adjacent_rooms=10,
                    ),
                )
            )

    assert {
        provision.provision_id for packet in packets for provision in packet.provisions
    } == {"provision.rules-60.08"}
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
    assert "one debtor and one garnishee" in issuance_text
    assert "six years from issue" in issuance_text
    assert "source of the information" in issuance_text

    service_text = " ".join(
        proposition.statement for proposition in packets[1].propositions.governing
    )
    assert "ordinary mail, personal service" in service_text
    assert "entitled to sue the garnishee in Ontario" in service_text
    assert "less ten dollars" in service_text
    assert "whichever is later" in service_text
    assert "within six years after notice issuance" in service_text
    assert "account opened after service" in service_text
    assert "subject to section 7 of the Wages Act" in service_text

    hearing_text = " ".join(
        proposition.statement for proposition in packets[2].propositions.governing
    )
    assert "genuine fact or law issue" in hearing_text
    assert "suspend payments to the creditor" in hearing_text
    assert "lesser of the debt" in hearing_text
    assert "remains liable" in hearing_text
    assert "forthwith serve" in hearing_text

    co_owner_text = " ".join(
        proposition.statement for proposition in packets[3].propositions.governing
    )
    assert "one-half is garnishable" in co_owner_text
    assert "personally or by an alternative" in co_owner_text
    assert "within thirty days after service" in co_owner_text
    assert "no co-owner is under disability" in co_owner_text
    assert "return the money to the garnishee" in co_owner_text
