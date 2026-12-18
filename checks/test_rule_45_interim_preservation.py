from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation


def _retrieve_then_ground(
    registry: Registry,
    query: str,
    issue_id: str,
) -> GroundedPacket:
    return analyze_ontario_civil_procedure(
        registry,
        AnalysisRequest(issue_id=issue_id, query=query, max_adjacent_rooms=10),
    )


def _all_propositions(packet: GroundedPacket):
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


@pytest.mark.parametrize(
    ("query", "issue_id", "provision_id", "proposition_ids", "fragments"),
    (
        (
            "Can the court preserve property relevant to a proceeding, authorize "
            "entry on party or nonparty property, and sell it if perishable or deteriorating?",
            "issue.interim-property-custody-preservation-and-sale",
            "provision.rules-45.01",
            {
                "proposition.court-may-order-interim-custody-or-preservation-"
                "and-authorize-entry",
                "proposition.perishable-deteriorating-or-other-property-may-be-"
                "sold-on-just-terms",
            },
            ("party or nonparty", "likely to deteriorate", "just terms"),
        ),
        (
            "If a party's right to a specific fund is disputed, may it be paid "
            "into court or otherwise secured on just terms?",
            "issue.disputed-specific-fund-security",
            "provision.rules-45.02",
            {
                "proposition.disputed-specific-fund-may-be-paid-into-court-or-otherwise-secured"
            },
            ("right to a specific fund", "otherwise secured"),
        ),
        (
            "If title to personal property is undisputed but the holder retains "
            "it for a debt, what security may replace it, who gets notice, and "
            "what happens after compliance?",
            "issue.personal-property-held-as-debt-security",
            "provision.rules-45.03",
            {
                "proposition.undisputed-title-debt-security-holder-may-be-"
                "replaced-by-payment-or-security",
                "proposition.recovery-affidavit-and-notice-reach-every-known-"
                "possession-claimant",
                "proposition.compliance-exchanges-held-property-for-pending-"
                "money-or-security",
            },
            (
                "does not dispute",
                "every known person",
                "awaits the proceeding's outcome",
            ),
        ),
    ),
)
def test_rule_45_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    provision_id: str,
    proposition_ids: set[str],
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(registry, query, issue_id)

    assert {item.provision_id for item in packet.provisions} == {provision_id}
    propositions = _all_propositions(packet)
    assert {item.proposition_id for item in propositions} == proposition_ids
    text = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in text for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_45_journeys_reuse_inspection_and_payment_paths(
    ontario_registry: Path,
) -> None:
    preservation = "issue.interim-property-custody-preservation-and-sale"
    inspection = "issue.property-inspection-order"
    fund = "issue.disputed-specific-fund-security"
    held = "issue.personal-property-held-as-debt-security"
    payment = "issue.payment-into-court-documents-direction-and-receipt"

    with Registry.open(ontario_registry) as registry:
        preservation_journey = explore_issue_journey(
            registry,
            preservation,
            max_depth=1,
        )
        fund_journey = explore_issue_journey(registry, fund, max_depth=1)
        held_journey = explore_issue_journey(registry, held, max_depth=1)

    assert {preservation, inspection} == {
        room.issue.issue_id for room in preservation_journey.rooms
    }
    assert {(preservation, PalaceRelation.AFFECTS, inspection)} == {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in preservation_journey.edges
    }
    assert {fund, payment} == {room.issue.issue_id for room in fund_journey.rooms}
    assert {held, payment} == {room.issue.issue_id for room in held_journey.rooms}
    assert {
        "provision.rules-32.01",
        "provision.rules-45.01",
        "provision.rules-45.02",
        "provision.rules-45.03",
        "provision.rules-72.02",
    } <= {
        item.provision_id
        for journey in (preservation_journey, fund_journey, held_journey)
        for item in journey.provisions
    }


def test_every_live_rule_45_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("45")
        results = tuple(
            confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        )

    assert len(results) == 3
    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)
