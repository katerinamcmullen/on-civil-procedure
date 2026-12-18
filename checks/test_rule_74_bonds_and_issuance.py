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

RULE_74_BOND_AND_ISSUANCE_ROOMS = {
    "issue.estate-appointment-bond-form-and-security-basis": {"74.11"},
    "issue.estate-appointment-bond-motions-and-consent-request": {"74.11"},
    "issue.estate-certificate-application-review-and-will-date": {"74.12"},
    "issue.estate-tax-deposit-and-compliance": {"74.13"},
    "issue.estate-certificate-issuance-refusal-and-referral": {"74.14"},
    "issue.estate-certificate-authentication": {"74.14.1"},
    "issue.estate-trustee-status-confirmation": {"74.14.2"},
}


def test_rule_74_bond_and_issuance_packets_are_grounded(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_74_BOND_AND_ISSUANCE_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 74 estate certificate bonds and issuance",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_74_BOND_AND_ISSUANCE_ROOMS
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
            packet.propositions.governing + packet.propositions.exception
        )
    ).casefold()
    assert "one suffices when estate assets do not exceed $100,000" in statements
    assert "every beneficiary's consent" in statements
    assert "execution between two specific dates" in statements
    assert "within six months" in statements
    assert "refers it to a judge" in statements
    assert "for use outside canada" in statements
    assert "original will and the deceased trustee's will" in statements


def test_rule_74_certificate_review_traverses_to_issuance_and_status_records(
    ontario_registry: Path,
) -> None:
    review = "issue.estate-certificate-application-review-and-will-date"
    tax = "issue.estate-tax-deposit-and-compliance"
    issuance = "issue.estate-certificate-issuance-refusal-and-referral"
    authentication = "issue.estate-certificate-authentication"
    status = "issue.estate-trustee-status-confirmation"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, review, max_depth=3)

    assert {review, tax, issuance, authentication, status} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (review, PalaceRelation.PREREQUISITE_FOR, tax),
        (tax, PalaceRelation.PREREQUISITE_FOR, issuance),
        (issuance, PalaceRelation.PREREQUISITE_FOR, authentication),
        (issuance, PalaceRelation.PREREQUISITE_FOR, status),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.rules-of-civil-procedure"
    }


def test_rule_74_bond_route_exposes_motion_and_consent_relief(
    ontario_registry: Path,
) -> None:
    bond = "issue.estate-appointment-bond-form-and-security-basis"
    relief = "issue.estate-appointment-bond-motions-and-consent-request"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, bond, max_depth=1)

    assert {bond, relief, "issue.motions-and-applications"} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert (bond, PalaceRelation.PREREQUISITE_FOR, relief) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_rule_74_bond_and_issuance_slice_has_direct_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        grounded = {
            provision.provision_id.removeprefix("provision.rules-")
            for issue_id in RULE_74_BOND_AND_ISSUANCE_ROOMS
            for provision in explore_issue(registry, issue_id).provisions
        }

    assert grounded == {
        "74.11",
        "74.12",
        "74.13",
        "74.14",
        "74.14.1",
        "74.14.2",
    }
